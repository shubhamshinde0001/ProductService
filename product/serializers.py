from rest_framework import serializers
from .models import Product, ProductImage, Category

class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ("id", "image", "alt_text")

class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ("id", "name", "slug")

class ProductSerializer(serializers.ModelSerializer):
    images = ProductImageSerializer(many=True, read_only=True)
    class Meta:
        model = Product
        fields = (
            "id","sku","name","description","price","category",
            "available","shop_id","shop_name","shop_lat","shop_lng",
            "tags","images","created_at","updated_at"
        )
        read_only_fields = ("shop_id","shop_name","shop_lat","shop_lng","created_at","updated_at")
