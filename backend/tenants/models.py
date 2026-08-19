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
    # An ALREADY-BUILT container image the tenant supplies for its own workload.
    # There is no registry and no build pipeline here — this is a reference to
    # something that already exists somewhere pullable.
    #
    # EMPTY STRING MEANS "use the platform default" (k8s_provisioner.TENANT_IMAGE).
    # Deliberately blank-not-null, for the same reason site_html and logo are:
    # a nullable column gives two different spellings of "unset" (None and ""),
    # and every reader then has to handle both or quietly mishandle one.
    #
    # 512 chars covers a fully-qualified reference with both a tag and a digest,
    # e.g. registry.example.com:5000/org/repo:v1.2.3@sha256:<64 hex> ~= 110.
    # Length is counted in CHARACTERS (see the logo comment above); image
    # references are ASCII by validation, so characters and bytes agree here —
    # unlike logo, where they do not.
    #
    # WHAT THIS FIELD IS NOT: it is not validated against a registry allowlist,
    # not required to be digest-pinned, and not signature-checked. Those are
    # admission-control decisions and belong in the controller, not in a model
    # field. See validate_image() in serializers.py.
    image = models.CharField(max_length=512, blank=True, default="")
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
