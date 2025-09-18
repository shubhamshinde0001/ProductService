from rest_framework import permissions

class IsShopOwner(permissions.BasePermission):
    """
    Allow access only to users with role 'shop_owner' (based on JWT claim or request.user).
    We assume authentication middleware decodes JWT and sets request.user or request.auth payload.
    """

    def has_permission(self, request, view):
        # If you use SimpleJWT and custom claim 'role':
        user = getattr(request, "user", None)
        if user and getattr(user, "is_authenticated", False):
            # If user has attr 'role' from token
            role = getattr(user, "role", None)
            if role is not None:
                return role == "shop_owner"
        # Fallback: check raw token payload
        payload = getattr(request, "auth", None)
        if payload and isinstance(payload, dict):
            return payload.get("role") == "shop_owner"
        return False

class IsShopOwnerOfProduct(permissions.BasePermission):
    """
    Allow object-level operations only if request.user (or token) corresponds to product.shop_id.
    """

    def has_object_permission(self, request, view, obj):
        # check owner by comparing shop id in token/payload
        payload = getattr(request, "auth", None)
        if payload and isinstance(payload, dict):
            token_shop_ids = payload.get("shop_ids") or []
            # token could carry single shop_id as int
            if isinstance(token_shop_ids, int):
                token_shop_ids = [token_shop_ids]
            return int(obj.shop_id) in [int(s) for s in token_shop_ids]
        # If request.user has attribute shop_id:
        shop_id = getattr(request.user, "shop_id", None)
        if shop_id:
            return int(obj.shop_id) == int(shop_id)
        return False
