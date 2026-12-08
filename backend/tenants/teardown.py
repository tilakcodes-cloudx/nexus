"""Full teardown of one tenant. Used by the Delete button (TenantViewSet.destroy) and by the expire_sites job,
so both always remove exactly the same things."""
from .k8s_provisioner import deprovision_tenant_namespace


def teardown_tenant(tenant):
    """Kubernetes namespace -> domains -> tenant users -> app database -> tenant row (drops the Postgres schema).
    Returns (steps, schema_ok). steps is one {'step','ok','detail'} per stage; schema_ok is False when the tenant row
    could not be deleted (the caller must treat the site as NOT gone)."""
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
        return steps, False
    return steps, True
