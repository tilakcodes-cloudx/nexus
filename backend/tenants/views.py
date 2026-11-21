from django.http import JsonResponse
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from .models import Tenant
from .serializers import TenantSerializer
from .k8s_provisioner import deprovision_tenant_namespace
from rest_framework.decorators import api_view
from rest_framework.response import Response as DRFResponse
import random

class TenantViewSet(viewsets.ModelViewSet):
    """
    GET  /api/tenants/            -> list all tenants
    POST /api/tenants/            -> create + auto-provision schema
    GET  /api/tenants/{id}/       -> tenant detail
    GET  /api/tenants/{id}/status/ -> provisioning status (polled by frontend)
    """
    queryset = Tenant.objects.exclude(schema_name="public")  # hide the internal public tenant
    serializer_class = TenantSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tenant = serializer.save()  # <-- schema creation happens here, inside .save()
        return Response(
            TenantSerializer(tenant).data,
            status=status.HTTP_201_CREATED
        )

    def destroy(self, request, *args, **kwargs):
        """
        DELETE /api/tenants/{id}/
        Full teardown: k8s namespace -> domains -> tenant users -> tenant row
        (dropping the Postgres schema). Returns per-step results so the UI can
        show what actually happened instead of assuming success.
        """
        tenant = self.get_object()
        schema = tenant.schema_name
        steps = []

        ok, msg = deprovision_tenant_namespace(schema)
        steps.append({'step': 'kubernetes', 'ok': ok, 'detail': msg})

        try:
            n = tenant.domains.count()
            tenant.domains.all().delete()
            steps.append({'step': 'domains', 'ok': True, 'detail': f'{n} removed'})
        except Exception as e:
            steps.append({'step': 'domains', 'ok': False, 'detail': str(e)})

        try:
            from accounts.models import TenantUser
            n, _ = TenantUser.objects.filter(tenant=tenant).delete()
            steps.append({'step': 'users', 'ok': True, 'detail': f'{n} removed'})
        except Exception as e:
            steps.append({'step': 'users', 'ok': False, 'detail': str(e)})

        try:
            from .tenant_db import drop_tenant_db
            _had = drop_tenant_db(schema)
            steps.append({'step': 'app database', 'ok': True, 'detail': 'dropped' if _had else 'none'})
        except Exception as e:
            steps.append({'step': 'app database', 'ok': False, 'detail': str(e)})

        try:
            tenant.delete(force_drop=True)  # drops the Postgres schema too
            steps.append({'step': 'schema', 'ok': True, 'detail': f'schema {schema} dropped'})
        except Exception as e:
            steps.append({'step': 'schema', 'ok': False, 'detail': str(e)})
            return JsonResponse({'ok': False, 'schema_name': schema, 'steps': steps}, status=500)

        return JsonResponse({'ok': all(s['ok'] for s in steps),
                             'schema_name': schema, 'steps': steps})

    @action(detail=False, methods=['get'])
    def mine(self, request):
        """GET /api/tenants/mine/ -> the logged-in tenant's own saved site."""
        tenant = getattr(request.user, 'tenant', None)
        if not tenant:
            return Response({'detail': 'no tenant for this user'}, status=404)
        return Response({
            'schema_name': tenant.schema_name,
            'name': tenant.name,
            'site_html': tenant.site_html or '',
            'theme_color': tenant.theme_color or '#22E0FF',
        })

    @action(detail=True, methods=['get'])
    def status(self, request, pk=None):
        """
        GET /api/tenants/{id}/status/
        Frontend polls this during the provisioning animation.
        """
        tenant = self.get_object()
        primary_domain = tenant.domains.filter(is_primary=True).first()
        return Response({
            "id": tenant.id,
            "name": tenant.name,
            "schema_name": tenant.schema_name,
            "status": tenant.status,
            "domain": primary_domain.domain if primary_domain else None,
        })

@api_view(['GET'])
def infra_status(request):
    """
    GET /api/infra/status
    STUB for now — real data comes from Kubernetes API in Phase 3.
    Shape is final; values will become real, not the endpoint contract.
    """
    return DRFResponse({
        "pod_count": 0,
        "cpu_usage_percent": 0,
        "mem_usage_percent": 0,
        "requests_per_sec": 0,
        "note": "stub — live data wires in during Phase 3"
    })
