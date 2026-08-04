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
    # The tenant's icon, chosen from the picker on /tenants. Stored because it
    # previously was not: the picker wrote to React state, the value was never
    # sent, there was no column to hold it, and the list view hardcoded '🏢' —
    # so a chosen emoji survived exactly until the next refresh.
    #
    # max_length is 16, not 1. Emoji are not one character: '🛡️' and '⚙️' are a
    # base codepoint plus U+FE0F VARIATION SELECTOR-16, so len() is 2, and a
    # max_length=1 column would silently reject half the picker.
    logo = models.CharField(max_length=16, default="🏢")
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
