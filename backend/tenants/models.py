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
    #
    # B3 UPDATE: the gate now lives in tenants/image_scan.py and runs in
    # TenantSerializer.create(). This field still holds WHAT THE TENANT TYPED,
    # deliberately — see image_resolved below.
    image = models.CharField(max_length=512, blank=True, default="")
    # App settings for a tenant-supplied image. Defaults reproduce the platform default exactly.
    container_port = models.PositiveIntegerField(default=8080)
    health_path = models.CharField(max_length=200, default="/")
    # NOT a secret store: stored in this row and in the Deployment spec.
    env = models.JSONField(default=dict, blank=True)
    # Opt-in: a Postgres role + schema for the tenant's app (see tenant_db.py). Create-only.
    database = models.BooleanField(default=False)
    # Persistent storage (create-only). 0 = none. See k8s_provisioner.build_tenant_deployment.
    volume_gb = models.PositiveIntegerField(default=0)
    volume_path = models.CharField(max_length=200, default='/data')
    # Extra services (internal, reachable by name inside the tenant namespace). See serializers._prepare_services.
    services = models.JSONField(default=list, blank=True)
    # Names only. Values live in the Kubernetes Secret <schema>-env and are never stored here.
    secret_env_names = models.JSONField(default=list, blank=True)

    # ---- B3: the image scan gate's record of what it admitted ----------------
    # The digest-pinned reference actually deployed — the exact bytes Trivy
    # scanned, from its Metadata.RepoDigests.
    #
    # WHY THIS IS A SEPARATE FIELD RATHER THAN REWRITING `image` IN PLACE:
    # `image` is create-only, and the redeploy guard in serializers.create()
    # compares a resubmitted image against it. Overwriting it with the pinned
    # form would make an ordinary idempotent redeploy — the tenant resubmitting
    # the same tag they originally typed — start failing with "currently on
    # nginx@sha256:...". The request of record and the artefact of record are
    # two different facts and they get two different columns.
    #
    # Empty means "no custom image", i.e. the platform default is in use and
    # nothing needed scanning.
    image_resolved = models.CharField(max_length=512, blank=True, default="")
    # When the gate last returned a verdict for this tenant, and what it said.
    # Stored because a gate that discards its evidence cannot explain itself
    # later: this is what lets anyone check WHY an image was admitted without
    # re-running a scan against a DB that has since moved on.
    #
    # HONEST LIMIT, worth knowing before trusting this: the scan happens ONCE,
    # at create. The digest makes the image immutable, so what runs cannot
    # change — but a CVE published tomorrow against an already-admitted image is
    # NOT caught, and this timestamp is how you can tell how stale the verdict
    # is. Periodic re-scanning is deferred, not solved.
    image_scanned_at = models.DateTimeField(null=True, blank=True)
    image_scan_summary = models.CharField(max_length=512, blank=True, default="")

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


class Submission(models.Model):
    """A student's project proposal. Students have no hosting rights; the admin reviews and hosts."""
    id = models.BigAutoField(primary_key=True)
    token = models.CharField(max_length=64, unique=True)
    title = models.CharField(max_length=120)
    description = models.TextField()
    student_name = models.CharField(max_length=100)
    email = models.EmailField()
    roll_no = models.CharField(max_length=30)
    department = models.CharField(max_length=80)
    guide = models.CharField(max_length=100, blank=True, default="")
    git_url = models.CharField(max_length=300)
    git_ref = models.CharField(max_length=100, blank=True, default="")
    stack = models.CharField(max_length=40, blank=True, default="")
    requested_subdomain = models.CharField(max_length=40, blank=True, default="")
    status = models.CharField(max_length=20, default="submitted")
    review_note = models.TextField(blank=True, default="")
    reviewed_by = models.CharField(max_length=150, blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    dockerfile_found = models.BooleanField(null=True, blank=True)
    expose_port = models.PositiveIntegerField(null=True, blank=True)
    check_note = models.CharField(max_length=300, blank=True, default="")
    tenant_schema = models.CharField(max_length=63, blank=True, default="")
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class SiteReport(models.Model):
    """A public report about a showcase site (abuse, broken, copied...). Reviewed by the admin in the queue."""
    submission = models.ForeignKey('Submission', null=True, blank=True, on_delete=models.SET_NULL, related_name='reports')
    site = models.CharField(max_length=63)
    reason = models.TextField()
    contact = models.CharField(max_length=200, blank=True, default='')
    ip_hash = models.CharField(max_length=64, blank=True, default='')
    status = models.CharField(max_length=12, default='open')  # open | dismissed | actioned
    created_at = models.DateTimeField(auto_now_add=True)
    handled_by = models.CharField(max_length=150, blank=True, default='')
    handled_at = models.DateTimeField(null=True, blank=True)


class AuditEntry(models.Model):
    """Append-only record of admin actions (who did what to which site/submission, and when). No edit or delete endpoint exists."""
    actor = models.CharField(max_length=150)
    action = models.CharField(max_length=40)
    target = models.CharField(max_length=120, blank=True, default='')
    detail = models.CharField(max_length=500, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
