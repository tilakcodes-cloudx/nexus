from django.core.management.base import BaseCommand
from django.utils import timezone

from tenants.models import Submission, Tenant
from tenants.submissions import _ttl_days
from tenants.audit import audit
from tenants.teardown import teardown_tenant


class Command(BaseCommand):
    help = ("Take down live student sites whose expiry has passed and archive their submission. "
            "Dry run by default: nothing is changed unless --apply is given. Does nothing when NEXUS_SITE_TTL_DAYS is not set.")

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='really take the sites down')

    def handle(self, *args, **opts):
        if _ttl_days() == 0:
            self.stdout.write('Sites do not expire on this install (NEXUS_SITE_TTL_DAYS is not set). Nothing to do.')
            return
        now = timezone.now()
        rows = (Submission.objects.filter(status='live', expires_at__lt=now)
                .exclude(tenant_schema='').exclude(tenant_schema='public'))
        self.stdout.write('%s: %d expired live site(s)' % ('APPLY' if opts['apply'] else 'DRY RUN', rows.count()))
        for s in rows:
            tenant = Tenant.objects.filter(schema_name=s.tenant_schema).first()
            what = 'site %s (expired %s)' % (s.tenant_schema, s.expires_at.date())
            if not opts['apply']:
                self.stdout.write('  would take down %s%s' % (what, '' if tenant else ' - site already gone, would just archive'))
                continue
            if tenant:
                steps, schema_ok = teardown_tenant(tenant)
                if not schema_ok:
                    self.stdout.write('  FAILED %s - left Live, will retry next run: %s' % (what, steps))
                    continue
            s.status = 'archived'
            s.reviewed_by = 'expiry job'
            s.review_note = 'Expired on %s and taken down automatically.' % s.expires_at.date()
            s.save()
            audit('expiry job', 'site.expired', 'site %s' % s.tenant_schema, 'expired %s' % s.expires_at.date())
            self.stdout.write('  taken down %s' % what)
