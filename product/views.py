from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import F, FloatField
from django.db.models.functions import Cast
from django.db.models import Value as V
from .models import Product, ProductImage, Category
from .serializers import ProductSerializer, ProductImageSerializer, CategorySerializer
from .permissions import IsShopOwner, IsShopOwnerOfProduct
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
import math

class ProductViewSet(viewsets.ModelViewSet):
    """
    ModelViewSet for Product.
    - list / retrieve: available to customers (and owners).
    - create/update/destroy: only shop owners and only for their shop (checked in perform_create/perform_update).
    Extra endpoints:
    - /products/search/?q=...&lat=..&lng=..&radius_km=...
    - /products/image-search/ (POST image file) -> calls image-search microservice
    """
    queryset = Product.objects.filter(available=True).order_by('-updated_at')
    serializer_class = ProductSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]  # object-level permissions handled below
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['category', 'price', 'sku']
    search_fields = ['name','description','tags','shop_name']
    ordering_fields = ['price','updated_at']

    def get_permissions(self):
        if self.action in ['create', 'update', 'partial_update', 'destroy', 'bulk_create']:
            return [IsShopOwner()]
        return super().get_permissions()

    def perform_create(self, serializer):
        # Shop info must come from token (we don't trust client)
        payload = getattr(self.request, "auth", None) or {}
        # payload may have 'shop_id' or 'shop_ids'
        shop_id = payload.get("shop_id") or (payload.get("shop_ids") and payload.get("shop_ids")[0])
        shop_name = payload.get("shop_name")
        shop_lat = payload.get("shop_lat")
        shop_lng = payload.get("shop_lng")
        # fallback: allow client fields only if no token (NOT recommended)
        if not shop_id:
            # optional: raise PermissionDenied
            raise Exception("No shop_id in token; cannot create product")
        serializer.save(shop_id=shop_id, shop_name=shop_name or "Unknown shop",
                        shop_lat=shop_lat, shop_lng=shop_lng)

    def perform_update(self, serializer):
        # ensure owner edits only their product
        obj = self.get_object()
        # check object-level permission
        perm = IsShopOwnerOfProduct()
        if not perm.has_object_permission(self.request, self, obj):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You can't modify products of other shops.")
        serializer.save()

    @action(detail=False, methods=['get'], url_path='search')
    def search(self, request):
        """
        Query params:
          - q: text query
          - lat, lng: customer location (floats)
          - radius_km: radius in kilometers (int/float)
          - category
        Returns products matching text and within radius, annotated with distance_km.
        """
        q = request.query_params.get('q')
        lat = request.query_params.get('lat')
        lng = request.query_params.get('lng')
        radius_km = float(request.query_params.get('radius_km') or 5.0)  # default 5 km

        qs = Product.objects.filter(available=True)

        if q:
            qs = qs.filter(name__icontains=q)  # simple text search; you can replace with full-text

        # If lat/lng provided, annotate with distance using Haversine
        if lat and lng:
            try:
                lat = float(lat); lng = float(lng)
                # Haversine calculation in annotation (approx)
                # formula adapted for DB annotation:
                # distance = 2 * R * ASIN( sqrt( sin^2((lat2-lat1)/2) + cos(lat1)*cos(lat2)*sin^2((lng2-lng1)/2) ) )
                R = 6371.0  # Earth radius in km
                from django.db.models import ExpressionWrapper, F, Func, Value
                # We'll push simple formula into DB using raw SQL function calls via Func
                # For cross-db portability you might compute in Python after filtering bounding box.
                # Simpler approach: compute exact distances in Python (when dataset small) — fallback below.
                # Here do a naive DB annotation using casted floats; if DB doesn't support trig funcs, fallback.
                qs = list(qs)  # fallback compute in python
                def haversine(p):
                    if p.shop_lat is None or p.shop_lng is None:
                        return None
                    lat2 = math.radians(p.shop_lat)
                    lng2 = math.radians(p.shop_lng)
                    lat1 = math.radians(lat)
                    lng1 = math.radians(lng)
                    dlat = lat2 - lat1
                    dlng = lng2 - lng1
                    a = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*(math.sin(dlng/2)**2)
                    c = 2 * math.asin(min(1, math.sqrt(a)))
                    return R * c
                # compute distances and filter
                results = []
                for p in qs:
                    d = haversine(p)
                    if d is None:
                        continue
                    if d <= radius_km:
                        results.append((p, d))
                # sort by distance
                results.sort(key=lambda x: x[1])
                serializer = ProductSerializer([r[0] for r in results], many=True, context={'request': request})
                data = serializer.data
                # annotate distance into response:
                for i, (_, dist) in enumerate(results):
                    data[i]['distance_km'] = round(dist, 3)
                return Response(data)
            except Exception as e:
                return Response({"detail": "Invalid lat/lng"}, status=status.HTTP_400_BAD_REQUEST)

        # otherwise just normal filtered list
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = ProductSerializer(page, many=True, context={'request': request})
            return self.get_paginated_response(serializer.data)
        serializer = ProductSerializer(qs, many=True, context={'request': request})
        return Response(serializer.data)

    @action(detail=False, methods=['post'], url_path='image-search')
    def image_search(self, request):
        """
        Accepts multipart/form-data with 'image' file.
        Calls external image-retrieval microservice that returns product identifiers or tags.
        We'll call a placeholder function here - replace with your model/service call.
        """
        image = request.FILES.get('image')
        if not image:
            return Response({"detail":"No image uploaded"}, status=status.HTTP_400_BAD_REQUEST)
        # Placeholder: call your image search/vision microservice:
        matches = call_image_search_service(image)  # returns list of product ids or tags

        if not matches:
            return Response({"results": []})

        # If matches are product ids:
        products = Product.objects.filter(id__in=matches, available=True)
        serializer = ProductSerializer(products, many=True, context={'request': request})
        return Response(serializer.data)

def call_image_search_service(image_file):
    """
    Placeholder - integrate with your image search microservice.
    Example:
      - POST image to /vision/search -> returns list of product ids or tags.
      - Or run feature extractor + query vector DB (faiss/milvus) and return product ids.
    For now, return [] to indicate no matches.
    """
    # TODO: replace with real call (requests.post to your microservice)
    return []
