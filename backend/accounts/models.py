from django.contrib.auth.models import AbstractUser
from django.db import models


class TenantUser(AbstractUser):
    """
    Global user table — lives in the PUBLIC schema (accounts is in
    SHARED_APPS only). One universal login for the whole platform.

    A user's `tenant` field decides what they can see:
      - super_admin: tenant is NULL. Sees the entire platform.
      - tenant_user: tenant is set. Sees only their own company.

    This is the Vercel/Netlify model: one login page, and the system
    resolves which company you belong to from your user record.
    """

    ROLE_CHOICES = [
        ('super_admin', 'Super Admin'),
        ('tenant_user', 'Tenant User'),
    ]
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='tenant_user')

    # Which company this user belongs to. NULL for platform super-admins.
    tenant = models.ForeignKey(
        'tenants.Tenant',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='users',
        help_text='The tenant this user belongs to. Null for super-admins.',
    )

    @property
    def is_super_admin(self):
        return self.role == 'super_admin'

    def __str__(self):
        scope = 'platform' if self.tenant is None else self.tenant.schema_name
        return f"{self.username} ({self.role} / {scope})"
