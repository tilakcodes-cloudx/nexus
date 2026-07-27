from django.db import models
from django_tenants.models import TenantMixin, DomainMixin


class Tenant(TenantMixin):
    """
    Each row here = one isolated company/tenant.
    TenantMixin gives us schema_name and auto_create_schema for free —
    saving a row here actually creates the Postgres schema.
    """
    name = models.CharField(max_length=255)
    admin_email = models.EmailField()
    theme_color = models.CharField(max_length=20, default="#00ffff")
    country = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=50, default="provisioning")
    site_html = models.TextField(blank=True, default="")
    created_on = models.DateField(auto_now_add=True)

    auto_create_schema = True  # this is the line that makes provisioning "real"

    def __str__(self):
        return self.name


class Domain(DomainMixin):
    """
    Maps a subdomain (acme.nexus.local) to a Tenant.
    This is what the routing middleware checks on every request.
    """
    pass
