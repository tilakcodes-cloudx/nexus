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

    @action(detail=True, methods=['get'])
    def logs(self, request, pk=None):
        """
        GET /api/tenants/{id}/logs/?pod=<name>&tail=200&previous=1
        Platform admins only. Reads the tenant's own pods; a pod name that is
        not one of this tenant's pods is refused.
        """
        u = request.user
        if not (getattr(u, 'is_superuser', False) or getattr(u, 'is_staff', False)):
            return Response({'detail': 'admin only'}, status=403)
        from kubernetes.client.exceptions import ApiException
        from .k8s_provisioner import get_k8s_clients
        tenant = self.get_object()
        ns = 'tenant-%s' % tenant.schema_name
        try:
            tail = max(1, min(int(request.query_params.get('tail', 200)), 1000))
        except ValueError:
            tail = 200
        previous = request.query_params.get('previous') in ('1', 'true')
        core_v1 = get_k8s_clients()[0]
        try:
            items = core_v1.list_namespaced_pod(ns).items
        except ApiException as e:
            return Response({'detail': 'cannot list pods: %s' % e.reason}, status=502)
        prefix = tenant.schema_name + '-app-'
        pods = [{
            'name': p.metadata.name,
            'phase': p.status.phase,
            'restarts': sum((c.restart_count or 0) for c in (p.status.container_statuses or [])),
        } for p in items if p.metadata.name.startswith(prefix)]
        if not pods:
            return Response({'pods': [], 'pod': None, 'lines': ''})
        want = request.query_params.get('pod') or pods[0]['name']
        if want not in [p['name'] for p in pods]:
            return Response({'detail': 'unknown pod for this tenant'}, status=404)
        try:
            resp = core_v1.read_namespaced_pod_log(
                name=want, namespace=ns, tail_lines=tail, previous=previous,
                timestamps=True, _preload_content=False)
            text = resp.data.decode('utf-8', 'replace')
        except ApiException as e:
            msg = ('This pod has not restarted, so there is no previous run. '
                   'Pick a pod with restarts above 0, or untick "previous run".'
                   if previous and e.status == 400 else 'no logs: %s' % (e.reason or e.status))
            return Response({'pods': pods, 'pod': want, 'lines': '', 'detail': msg})
        return Response({'pods': pods, 'pod': want, 'lines': text[-64000:]})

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


# ---- Build from GitHub (admin only) ---------------------------------------
def _is_admin(user):
    return bool(user and (user.is_superuser or user.is_staff))


@api_view(['POST'])
def build_start(request):
    """POST /api/builds/  {git_url, ref?, subdomain}"""
    if not _is_admin(request.user):
        return Response({'detail': 'admin only'}, status=403)
    from . import builds
    from kubernetes.client.rest import ApiException
    from .capacity import site_cap_problem
    _cap = site_cap_problem(request.data.get('subdomain'))
    if _cap:
        return Response({'detail': _cap}, status=400)
    try:
        out = builds.start_build(request.data.get('git_url'), request.data.get('ref'),
                                 request.data.get('subdomain'))
    except builds.BuildError as e:
        return Response({'detail': str(e)}, status=400)
    except ApiException as e:
        return Response({'detail': 'cannot start build: %s' % (e.reason or e.status)}, status=502)
    return Response(out, status=201)


@api_view(['GET'])
def build_status(request, job_id):
    """GET /api/builds/<id>/ -> {id, state, log, image}"""
    if not _is_admin(request.user):
        return Response({'detail': 'admin only'}, status=403)
    from . import builds
    from kubernetes.client.rest import ApiException
    try:
        return Response(builds.get_build(job_id))
    except builds.BuildError as e:
        return Response({'detail': str(e)}, status=404)
    except ApiException as e:
        return Response({'detail': 'cannot read build: %s' % (e.reason or e.status)}, status=502)
