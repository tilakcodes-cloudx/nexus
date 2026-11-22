"""Per-tenant database: a Postgres role + schema `app_<tenant>` inside the platform database.

The role owns only its own schema, has a connection limit and statement timeout, and has no
grants on the platform's tables or on other tenants' schemas. The password is returned once and
goes into a Kubernetes Secret in the tenant namespace; it is never stored in the tenant row.
"""
import re
import secrets

from django.conf import settings
from django.db import connection, transaction

_NAME = re.compile(r'^[a-z][a-z0-9]{1,29}$')
CONNECTION_LIMIT = 5
STATEMENT_TIMEOUT = '30s'


def role_name(schema_name):
    if not _NAME.match(schema_name or ''):
        raise ValueError('invalid tenant name for a database role: %r' % (schema_name,))
    return 'app_' + schema_name


def _exists(cur, role):
    cur.execute("select 1 from pg_roles where rolname = '%s'" % role)
    return cur.fetchone() is not None


def ensure_role(schema_name):
    """Create the role and schema if missing. Returns the new password, or None if it already existed."""
    role = role_name(schema_name)
    with transaction.atomic(), connection.cursor() as cur:
        if _exists(cur, role):
            return None
        pw = secrets.token_urlsafe(24)  # [A-Za-z0-9_-] only, safe to inline
        cur.execute("create role %s login password '%s' connection limit %d" % (role, pw, CONNECTION_LIMIT))
        cur.execute("grant %s to current_user with set true" % role)  # PG16: creator may not SET ROLE otherwise
        cur.execute("alter role %s set statement_timeout = '%s'" % (role, STATEMENT_TIMEOUT))
        cur.execute("create schema %s authorization %s" % (role, role))
        cur.execute("alter role %s set search_path = %s" % (role, role))
        return pw


def reset_password(schema_name):
    role = role_name(schema_name)
    pw = secrets.token_urlsafe(24)
    with connection.cursor() as cur:
        cur.execute("alter role %s password '%s'" % (role, pw))
    return pw


def drop_tenant_db(schema_name):
    """Drop the role, its schema and anything it owns. Idempotent. Returns True if it existed."""
    role = role_name(schema_name)
    with connection.cursor() as cur:
        if not _exists(cur, role):
            return False
        cur.execute("select pg_terminate_backend(pid) from pg_stat_activity where usename = '%s'" % role)
        cur.execute("drop schema if exists %s cascade" % role)
        cur.execute("drop owned by %s cascade" % role)
        cur.execute("drop role if exists %s" % role)
    return True


def secret_data(schema_name, password):
    d = settings.DATABASES['default']
    role = role_name(schema_name)
    host = d['HOST']
    if '.' not in host:
        host = host + '.nexus.svc.cluster.local'  # tenant pods are in another namespace
    port = str(d['PORT'])
    return {
        'DATABASE_URL': 'postgresql://%s:%s@%s:%s/%s?sslmode=disable' % (role, password, host, port, d['NAME']),
        'PGHOST': host, 'PGPORT': port, 'PGDATABASE': d['NAME'], 'PGUSER': role, 'PGPASSWORD': password,
    }
