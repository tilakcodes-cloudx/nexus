import re

from .k8s_provisioner import provision_tenant_namespace
from rest_framework import serializers
from .models import Tenant, Domain
from accounts.models import TenantUser

# A container reference: [registry[:port]/]name[:tag][@digest]
#
# THIS IS SHAPE VALIDATION, NOT SECURITY POLICY, AND THE DIFFERENCE MATTERS.
# It rejects input that is not a reference at all — embedded whitespace, control
# characters, shell metacharacters, an uppercase repository name (which OCI
# forbids and which registries reject with a confusing 400 much later).
#
# It deliberately does NOT decide WHICH images are allowed. No registry
# allowlist, no digest requirement, no signature check, no tag policy. Those are
# admission-control decisions with an operator behind them, and putting a half
# version of them here would be worse than nothing: it would look like a policy
# while enforcing an arbitrary subset, and the real controller would then have to
# guess which rules it could trust. Passing this regex means "this is a
# well-formed reference", never "this image is safe to run".
_IMAGE_RE = re.compile(
    r'^'
    r'(?:(?P<registry>[a-z0-9]([a-z0-9.\-]*[a-z0-9])?(?::\d{1,5})?)/)?'
    r'(?P<name>[a-z0-9]+(?:[._\-/][a-z0-9]+)*)'
    r'(?::(?P<tag>[\w][\w.\-]{0,127}))?'
    r'(?:@(?P<digest>[a-z0-9]+(?:[.+_-][a-z0-9]+)*:[a-fA-F0-9]{32,}))?'
    r'$'
)

# Matches the column width in models.Tenant.image. DRF REJECTS over-length input
# rather than truncating it (verified when logo was added), which is what we
# want: a silently truncated image reference would point somewhere real and
# wrong.
IMAGE_MAX_LENGTH = 512


class TenantSerializer(serializers.ModelSerializer):
    subdomain = serializers.CharField(write_only=True, help_text="e.g. 'tilak' -> tilak.orcanexus.online")
    # The login the tenant-user will sign in with. Super-admin sets these.
    username = serializers.CharField(write_only=True, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, required=False, allow_blank=True, style={'input_type': 'password'})

    class Meta:
        model = Tenant
        fields = [
            'id', 'schema_name', 'name', 'admin_email',
            'theme_color', 'logo', 'country', 'status', 'created_on',
            'subdomain', 'site_html', 'username', 'password', 'image',
        ]
        read_only_fields = ['id', 'schema_name', 'status', 'created_on']

    def validate_subdomain(self, value):
        # Normalize only. Redeploy of an existing subdomain is allowed and is
        # handled as an upsert in create().
        return value.lower().strip()

    def validate_image(self, value):
        """Shape-check a tenant-supplied image reference. Empty = use the default.

        Every rejection path raises. There is no branch here that quietly
        normalises bad input into something plausible — a wrong-but-well-formed
        image reference points at a real image somewhere, and the failure would
        surface as a running container nobody chose rather than as a 400.
        """
        if value is None:
            return ""
        value = value.strip()
        if not value:
            # Explicitly the "use the platform default" value, not a failure.
            return ""
        if len(value) > IMAGE_MAX_LENGTH:
            raise serializers.ValidationError(
                'Image reference is %d characters; the maximum is %d.'
                % (len(value), IMAGE_MAX_LENGTH))
        # Checked before the regex so the error names the actual problem. The
        # regex would reject these too, but with a generic "not a valid
        # reference" that sends the reader looking in the wrong place.
        if any(c.isspace() for c in value):
            raise serializers.ValidationError(
                'Image reference contains whitespace: %r' % value)
        bad = set(value) & set(';|&$`<>()[]{}!*?\\"\'\n\r\t')
        if bad:
            raise serializers.ValidationError(
                'Image reference contains illegal character(s): %s'
                % ' '.join(sorted(bad)))
        if not _IMAGE_RE.match(value):
            raise serializers.ValidationError(
                'Not a well-formed image reference: %r. Expected '
                '[registry[:port]/]name[:tag][@digest], lowercase name.' % value)
        return value

    def validate_username(self, value):
        # Don't hard-block here — create() only creates a TenantUser when one
        # doesn't already exist, so redeploys reusing the same login are fine.
        return value

    def create(self, validated_data):
        subdomain = validated_data.pop('subdomain')
        username = validated_data.pop('username', '') or ''
        password = validated_data.pop('password', '') or ''
        schema_name = subdomain.lower().strip()

        existing = Tenant.objects.filter(schema_name=schema_name).first()

        if existing:
            # ---- REDEPLOY: update this tenant's site, then re-provision ----
            # 'logo' belongs here for the same reason 'theme_color' does — a
            # redeploy that changes the icon must persist it, not silently keep
            # the old one while the form shows the new pick.
            #
            # 'image' is deliberately NOT in this list: image is CREATE-ONLY for
            # now. Allowing it here would make every redeploy an image-swap
            # surface, which is a larger door than the one being opened, and the
            # 409 patch branch in provision_tenant_namespace() would roll it into
            # production silently.
            #
            # But refusing must be LOUD. Dropping a supplied image on the floor
            # would return 201 with the tenant still on its old image — the
            # caller would have every reason to believe the swap happened. So a
            # redeploy that tries to CHANGE the image is a 400; one that repeats
            # the current value is a no-op, because an idempotent redeploy of an
            # unchanged payload must keep working.
            requested_image = validated_data.pop('image', None)
            if requested_image and requested_image != existing.image:
                raise serializers.ValidationError({'image': (
                    'Image is create-only and cannot be changed on redeploy. '
                    'Tenant %r is currently on %r. Delete and recreate the '
                    'tenant to change its image.'
                    % (schema_name, existing.image or '<platform default>'))})
            for field in ('name', 'admin_email', 'theme_color', 'logo', 'country', 'site_html'):
                if field in validated_data:
                    setattr(existing, field, validated_data[field])
            existing.status = "provisioning"
            existing.save()
            tenant = existing
        else:
            # ---- FIRST DEPLOY: create tenant ----
            tenant = Tenant.objects.create(
                schema_name=schema_name,
                status="provisioning",
                **validated_data
            )
            # Internal domain (kept for backward compat) + REAL public domain.
            Domain.objects.get_or_create(
                domain=f"{schema_name}.nexus.local", tenant=tenant,
                defaults={'is_primary': True},
            )
            Domain.objects.get_or_create(
                domain=f"{schema_name}.orcanexus.online", tenant=tenant,
                defaults={'is_primary': False},
            )
            # Create the tenant's login user (global table, linked to this tenant).
            if username and password and not TenantUser.objects.filter(username=username).exists():
                TenantUser.objects.create_user(
                    username=username,
                    password=password,
                    role='tenant_user',
                    tenant=tenant,
                    email=validated_data.get('admin_email', ''),
                )

        # Real Kubernetes provisioning (namespace, pods, svc, hpa, ingress).
        # Idempotent: refreshes the ConfigMap and rolls pods when HTML changes.
        #
        # tenant.image is read from the ROW, never from validated_data, so the
        # redeploy path above cannot smuggle a new image past the create-only
        # rule. Empty string -> the provisioner falls back to TENANT_IMAGE.
        provision_tenant_namespace(
            schema_name,
            site_html=tenant.site_html or "",
            image=tenant.image or None,
        )
        tenant.status = "active"
        tenant.save(update_fields=["status"])
        return tenant
