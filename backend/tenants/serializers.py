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

        # schema_name must be lowercase, no dots/dashes issues — enforce it here
        schema_name = subdomain.lower().strip()

        tenant = Tenant.objects.create(
            schema_name=schema_name,
            status="active",
            **validated_data
        )
        # This is the line that actually creates the domain mapping
        Domain.objects.create(
            domain=f"{schema_name}.nexus.local",
            tenant=tenant,
            is_primary=True,
        )
        return tenant
