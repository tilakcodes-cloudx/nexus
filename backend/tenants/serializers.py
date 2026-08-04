from .k8s_provisioner import provision_tenant_namespace
from rest_framework import serializers
from .models import Tenant, Domain
from accounts.models import TenantUser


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
            'subdomain', 'site_html', 'username', 'password',
        ]
        read_only_fields = ['id', 'schema_name', 'status', 'created_on']

    def validate_subdomain(self, value):
        # Normalize only. Redeploy of an existing subdomain is allowed and is
        # handled as an upsert in create().
        return value.lower().strip()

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
        provision_tenant_namespace(schema_name, site_html=tenant.site_html or "")
        tenant.status = "active"
        tenant.save(update_fields=["status"])
        return tenant
