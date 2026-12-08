"""Site ceiling for the whole platform. NEXUS_MAX_SITES unset or 0 = no limit (other installs are unaffected)."""
import os

from .models import Tenant


def site_cap_problem(schema_name):
    """A message if creating this NEW site would exceed NEXUS_MAX_SITES, else None. Redeploys are never blocked."""
    try:
        cap = int(os.environ.get('NEXUS_MAX_SITES', '0') or 0)
    except ValueError:
        return None
    if cap <= 0:
        return None
    name = (schema_name or '').lower().strip()
    if Tenant.objects.filter(schema_name=name).exists():
        return None
    if Tenant.objects.exclude(schema_name='public').count() >= cap:
        return 'The platform has reached its limit of %d sites. Take a site down before hosting a new one.' % cap
    return None
