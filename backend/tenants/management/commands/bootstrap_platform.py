import os
import re

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from tenants.models import Domain, Tenant

_HOST = re.compile(r'^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$')


class Command(BaseCommand):
    help = ("Create the platform's public tenant, its API domain and the first super-admin. Safe to run again: "
            "anything that already exists is left alone. The admin password is read from NEXUS_ADMIN_PASSWORD "
            "(never from the command line) and is only needed when the admin does not exist yet.")

    def add_arguments(self, p):
        p.add_argument('--base-domain', default=os.environ.get('NEXUS_BASE_DOMAIN', ''))
        p.add_argument('--api-host', default=os.environ.get('NEXUS_API_HOST', ''))
        p.add_argument('--admin-username', default='admin')
        p.add_argument('--admin-email', default='')

    def handle(self, *args, **o):
        base = o['base_domain'].strip().strip('.').lower()
        api = (o['api_host'].strip().strip('.').lower() or ('api.' + base if base else ''))
        if not api or not _HOST.match(api):
            raise CommandError('Give --base-domain (or NEXUS_BASE_DOMAIN) or --api-host, as a plain host name.')
        email = o['admin_email'] or ('admin@' + (base or api))
        name = o['admin_username'].strip()
        if not name:
            raise CommandError('--admin-username must not be empty.')

        t = Tenant.objects.filter(schema_name='public').first()
        if t:
            self.stdout.write('public tenant: already exists')
        else:
            t = Tenant.objects.create(schema_name='public', name='NEXUS Platform', admin_email=email, status='active')
            self.stdout.write('public tenant: created')

        d = Domain.objects.filter(domain=api).first()
        if d and d.tenant_id != t.pk:
            raise CommandError('The domain %s already belongs to another tenant.' % api)
        if d:
            self.stdout.write('api domain %s: already exists' % api)
        else:
            Domain.objects.create(domain=api, tenant=t, is_primary=True)
            self.stdout.write('api domain %s: created' % api)

        U = get_user_model()
        if U.objects.filter(username=name).exists():
            self.stdout.write('admin %s: already exists (password left unchanged)' % name)
            return
        pw = os.environ.get('NEXUS_ADMIN_PASSWORD', '')
        if len(pw) < 12:
            raise CommandError('NEXUS_ADMIN_PASSWORD must be set and at least 12 characters to create the admin.')
        if pw.lower() == name.lower():
            raise CommandError('The admin password must not be the username.')
        U.objects.create_user(username=name, email=email, password=pw, role='super_admin',
                              is_staff=True, is_superuser=True, tenant=None)
        self.stdout.write('admin %s: created' % name)
