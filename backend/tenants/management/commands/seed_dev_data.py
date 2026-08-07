from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django_tenants.utils import get_public_schema_name, schema_exists

from tenants.models import Tenant, Domain


def guard_not_production(force=False):
    """
    Refuse to seed demo tenants into a populated platform.

    TWO conditions, and the second one is why this is not just a DEBUG check.

    `settings.DEBUG` is the intuitive gate and it is checked first. But on this
    node DEBUG is HARDCODED True at settings.py:27 — it does not even read the
    DEBUG value in .env — so a DEBUG-only gate would never fire here. A guard
    that cannot fire on the machine it is meant to protect is the same
    green-over-nothing this codebase keeps hitting (hard rule #2).

    So the effective condition is the second: if any non-public tenant already
    exists, this is a real platform and not a fresh dev box, and seeding a demo
    "Acme Corp" into it is almost certainly a mistake. That one DOES fire today.

    `--force` exists so the refusal is overridable by someone who means it,
    rather than tempting anyone to comment the guard out.
    """
    if force:
        return

    if not settings.DEBUG:
        raise CommandError(
            "REFUSING TO SEED: settings.DEBUG is False, so this looks like a "
            "production configuration. seed_dev_data creates demo tenants and "
            "is a development convenience.\n"
            "  Re-run with --force if you genuinely intend to seed here."
        )

    existing = sorted(
        t.schema_name for t in Tenant.objects.all()
        if t.schema_name != get_public_schema_name()
    )
    if existing:
        raise CommandError(
            f"REFUSING TO SEED: this platform already has real tenants "
            f"({', '.join(existing)}).\n"
            f"\n"
            f"  seed_dev_data creates demo tenants (Acme Corp at "
            f"acme.nexus.local). Adding one to a populated platform would put a "
            f"fake tenant alongside real ones — it would consume a namespace, "
            f"appear in the dashboard, and need adding to REAL_TENANTS and "
            f"Terraform like any other.\n"
            f"\n"
            f"  NOTE: settings.DEBUG is True here, so the DEBUG check above did "
            f"NOT catch this. DEBUG is hardcoded at settings.py:27.\n"
            f"\n"
            f"  Re-run with --force if you genuinely intend to seed here."
        )


def guard_no_orphan_schema(schema_name):
    """
    Refuse to seed a tenant whose Postgres schema already exists without a
    matching row in public.tenants_tenant.

    WHY THIS EXISTS — a real silent-adoption bug, live here until 2026-08-07.

    Tenant.auto_create_schema is True, so TenantMixin.save() calls
    create_schema(check_if_exists=True). Read what that does on the
    existing-schema path (django_tenants/models.py):

        if check_if_exists and schema_exists(self.schema_name):
            return False

    It returns False. It does NOT raise, does NOT migrate, does NOT drop.
    So saving a Tenant row over a pre-existing schema SILENTLY ADOPTS that
    schema in whatever state it is in, and reports success.

    That was not theoretical. Five orphan schemas (acme, cyberdyne,
    cyberdynetwo, skynet, wayne) survived from 2026-07-12/13 with no tenant
    row. Running this command would have adopted `acme` frozen at its July-12
    migration state — 20 migrations, carrying three tables the current tenant
    layout does not create (accounts_tenantuser and its two join tables, from
    before `accounts` moved to SHARED_APPS) — and, worse, a superuser row with
    is_superuser / is_staff / is_active all True and a password nobody had set
    in that era. That account would have become reachable at acme.nexus.local.

    Hard rule #2: no silent failures. Adopting unknown state while printing
    "Created acme tenant" is exactly the green-over-nothing this codebase keeps
    getting bitten by. Refuse loudly instead and make a human decide.

    The public schema is deliberately EXEMPT: it always pre-exists and
    django-tenants expects the public tenant to adopt it. That is the one
    legitimate adoption, and special-casing it here is why this guard can be
    applied unconditionally to every other tenant.
    """
    if schema_name == get_public_schema_name():
        return

    if not schema_exists(schema_name):
        return

    raise CommandError(
        f"REFUSING TO SEED '{schema_name}': its Postgres schema already exists "
        f"but has no row in public.tenants_tenant.\n"
        f"\n"
        f"  Saving a Tenant row now would NOT create a fresh schema. "
        f"create_schema(check_if_exists=True) returns False without raising, so "
        f"Django would silently ADOPT the existing '{schema_name}' schema at "
        f"whatever migration state it is frozen in — including any user accounts "
        f"it still contains — and report success.\n"
        f"\n"
        f"  Inspect it before deciding:\n"
        f"    \\dt \"{schema_name}\".*\n"
        f"    select * from \"{schema_name}\".django_migrations order by id desc limit 5;\n"
        f"    select username, is_superuser, is_active from "
        f"\"{schema_name}\".accounts_tenantuser;   -- may not exist\n"
        f"\n"
        f"  Then either DROP SCHEMA \"{schema_name}\" CASCADE; (destroys its "
        f"contents) and re-run, or adopt it deliberately by creating the Tenant "
        f"row yourself once you know what is in it.\n"
        f"\n"
        f"  This command will not choose for you."
    )


class Command(BaseCommand):
    help = (
        "Seeds dev tenants: public + acme. Development only — refuses to run "
        "against a populated platform unless --force is given."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Seed even if this looks like a real platform (DEBUG off, or "
                 "non-public tenants already present). Does NOT bypass the "
                 "orphan-schema guard — that one is never overridable.",
        )

    def handle(self, *args, **options):
        guard_not_production(force=options["force"])

        if not Tenant.objects.filter(schema_name="public").exists():
            guard_no_orphan_schema("public")
            public_tenant = Tenant(
                schema_name="public", name="Public",
                admin_email="admin@nexus.local", status="active"
            )
            public_tenant.save()
            Domain.objects.create(domain="nexus.local", tenant=public_tenant, is_primary=True)
            self.stdout.write(self.style.SUCCESS("Created public tenant"))

        if not Tenant.objects.filter(schema_name="acme").exists():
            guard_no_orphan_schema("acme")
            acme = Tenant(
                schema_name="acme", name="Acme Corp",
                admin_email="admin@acme.com", theme_color="#ff00ff",
                country="India", status="active"
            )
            acme.save()
            Domain.objects.create(domain="acme.nexus.local", tenant=acme, is_primary=True)
            self.stdout.write(self.style.SUCCESS("Created acme tenant"))

        self.stdout.write(self.style.SUCCESS("Seed complete."))
