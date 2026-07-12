from .k8s_provisioner import provision_tenant_namespace
from rest_framework import serializers
from .models import Tenant, Domain


class TenantSerializer(serializers.ModelSerializer):
    subdomain = serializers.CharField(write_only=True, help_text="e.g. 'acme' -> acme.nexus.local")

    class Meta:
        model = Tenant
        fields = [
            'id', 'schema_name', 'name', 'admin_email',
            'theme_color', 'country', 'status', 'created_on',
            'subdomain',
        ]
        read_only_fields = ['id', 'schema_name', 'status', 'created_on']

    def validate_subdomain(self, value):
        schema_name = value.lower().strip()
        if Tenant.objects.filter(schema_name=schema_name).exists():
            raise serializers.ValidationError(
                f"Subdomain '{schema_name}' is already taken."
            )
        return value

    def create(self, validated_data):
        subdomain = validated_data.pop('subdomain')
        schema_name = subdomain.lower().strip()

        tenant = Tenant.objects.create(
            schema_name=schema_name,
            status="provisioning",  # honest state while k8s work happens
            **validated_data
        )
        Domain.objects.create(
            domain=f"{schema_name}.nexus.local",
            tenant=tenant,
            is_primary=True,
        )

        # Real Kubernetes provisioning — this is the actual infrastructure moment
        provision_tenant_namespace(schema_name)

        tenant.status = "active"
        tenant.save(update_fields=["status"])

        return tenant
