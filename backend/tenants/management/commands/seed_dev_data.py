from django.core.management.base import BaseCommand
from tenants.models import Tenant, Domain


class Command(BaseCommand):
    help = "Seeds dev tenants: public + acme. Safe to re-run."

    def handle(self, *args, **options):
        if not Tenant.objects.filter(schema_name="public").exists():
            public_tenant = Tenant(
                schema_name="public", name="Public",
                admin_email="admin@nexus.local", status="active"
            )
            public_tenant.save()
            Domain.objects.create(domain="nexus.local", tenant=public_tenant, is_primary=True)
            self.stdout.write(self.style.SUCCESS("Created public tenant"))

        if not Tenant.objects.filter(schema_name="acme").exists():
            acme = Tenant(
                schema_name="acme", name="Acme Corp",
                admin_email="admin@acme.com", theme_color="#ff00ff",
                country="India", status="active"
            )
            acme.save()
            Domain.objects.create(domain="acme.nexus.local", tenant=acme, is_primary=True)
            self.stdout.write(self.style.SUCCESS("Created acme tenant"))

        self.stdout.write(self.style.SUCCESS("Seed complete."))
