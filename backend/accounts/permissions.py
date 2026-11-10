from rest_framework.permissions import BasePermission


class IsSuperAdmin(BasePermission):
    """Platform operators only. No token -> 401, a tenant user -> 403."""
    message = 'super admin only'

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and getattr(u, 'is_super_admin', False))
