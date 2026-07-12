from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import TenantUser


@admin.register(TenantUser)
class TenantUserAdmin(UserAdmin):
    list_display = ('username', 'email', 'role', 'is_staff')
    fieldsets = UserAdmin.fieldsets + (
        ('Tenant Role', {'fields': ('role',)}),
    )
