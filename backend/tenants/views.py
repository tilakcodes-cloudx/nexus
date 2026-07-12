from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from .models import Tenant
from .serializers import TenantSerializer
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
