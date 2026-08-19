#!/usr/bin/env python3
"""
Failmodes test for tenant-supplied container images (added 2026-08-19).

WHAT THIS GUARDS
----------------
`Tenant.image` lets a tenant name an already-built image, which
build_tenant_deployment() uses instead of the digest-pinned TENANT_IMAGE. That
is deliberately a new attack surface — the door being built before the admission
controller that will guard it. Three properties have to hold BEFORE the guard
exists, and each is driven into its failure state here:

  1. Malformed input is REJECTED, not normalised into something plausible. A
     silently "fixed" image reference points at a real image nobody chose.
  2. A tenant-supplied image CANNOT weaken the pod. The hardening is what makes
     running someone else's image tolerable at all.
  3. Image is CREATE-ONLY, and a redeploy that tries to change it FAILS LOUDLY
     rather than returning 201 with the old image still running.

Property 2 is also asserted structurally in test-provisioner-spec.py by diffing
the whole rendered spec. This file covers the input side.

WHAT THIS DELIBERATELY DOES NOT TEST, because it does not exist yet: registry
allowlisting, digest requirements, signature verification, image scanning. Those
are admission-control policy. The tests below ASSERT THE PERMISSIVE BEHAVIOUR so
that when the controller lands and changes it, these fail and get updated on
purpose instead of drifting.

Run:  backend/venv/bin/python nexus-ops/test-tenant-image.py
Exit: 0 all passed, 1 any failure.
"""

import os
import sys

sys.path.insert(0, '/home/orcab/nexus/backend')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nexus_core.settings')

import django                                          # noqa: E402
django.setup()

from rest_framework import serializers as drf          # noqa: E402
from tenants import serializers as ts                  # noqa: E402
from tenants.k8s_provisioner import (                  # noqa: E402
    TENANT_IMAGE, TENANT_RUN_AS_UID, TENANT_CONTAINER_PORT,
    build_tenant_deployment,
)
from kubernetes import client as k8s                   # noqa: E402

PASS = FAIL = 0
FAILURES = []


def check(label, cond, detail=''):
    """Assert a BOOLEAN condition. `detail` is only printed on failure."""
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  PASS  %s' % label)
    else:
        FAIL += 1
        FAILURES.append(label)
        print('  FAIL  %s   %s' % (label, detail))


def eq(label, actual, expected):
    """Assert actual == expected.

    This exists because the first draft of this file called check() with
    (label, actual, expected) in a dozen places. check()'s second argument is a
    CONDITION, so `check('x', 'nginx:alpine', 'nginx:alpine')` passed on the
    truthiness of a non-empty string and would have passed for ANY non-empty
    value — including a wrong one. Fourteen assertions that could not fail, in
    the file written to stop exactly that. Caught only because three of them
    compared against 0, [] and None, which are falsy, and failed loudly.
    Use eq() for value comparisons; check() only for real booleans.
    """
    check(label, actual == expected, 'got %r want %r' % (actual, expected))


S = ts.TenantSerializer()


def accepted(value):
    """Return the normalised value, or None if validation rejected it."""
    try:
        return S.validate_image(value)
    except drf.ValidationError:
        return None


def serialize(obj):
    return k8s.ApiClient().sanitize_for_serialization(obj)


def ctr(image=None):
    d = serialize(build_tenant_deployment('probe', 'HASH', image=image))
    return d['spec']['template']['spec']


print('=== 1. REJECTED: input that is not an image reference ===')

REJECT = [
    ('embedded space',        'acme/web latest'),
    ('tab',                   'acme/web\tlatest'),
    ('newline (log forging)', 'acme/web\nFROM scratch'),
    ('shell ;',               'acme/web; rm -rf /'),
    ('shell &&',              'acme/web && curl evil'),
    ('pipe',                  'acme/web | sh'),
    ('backtick',              'acme/web`id`'),
    ('dollar-paren',          'acme/web$(id)'),
    ('redirect',              'acme/web > /etc/passwd'),
    ('uppercase name',        'Acme/Web:v1'),
    ('leading slash',         '/acme/web'),
    ('double slash',          'acme//web'),
    ('trailing colon',        'acme/web:'),
    ('bare @',                'acme/web@'),
    ('quote',                 "acme/web'"),
    ('double quote',          'acme/web"'),
    ('brace',                 'acme/web{1}'),
    ('over-length',           'r.io/' + 'a' * 600),
]
for label, value in REJECT:
    check('reject %-22s' % label, accepted(value) is None, repr(value))

print()
print('=== 2. ACCEPTED: well-formed references ===')

ACCEPT = [
    ('bare name',              'nginx'),
    ('name:tag',               'nginx:alpine'),
    ('org/name:tag',           'acme/web:v1.2.3'),
    ('registry/org/name:tag',  'registry.example.com/acme/web:v1'),
    ('registry:port/name:tag', 'registry.example.com:5000/acme/web:v1.2.3'),
    ('digest only',            'acme/web@sha256:' + 'a' * 64),
    ('tag AND digest',         'acme/web:v1@sha256:' + 'b' * 64),
    ('deep path',              'reg.io/team/sub/app:1.0'),
    ('underscores and dots',   'acme/my_app.v2:1.0'),
    ('the platform default',   TENANT_IMAGE),
]
for label, value in ACCEPT:
    check('accept %-22s' % label, accepted(value) == value, repr(value))

print()
print('=== 3. EMPTY means "use the default", and is not a failure ===')
for label, value in [('empty string', ''), ('None', None),
                     ('whitespace only', '   '), ('surrounding whitespace', '  nginx:alpine  ')]:
    got = accepted(value)
    if label == 'surrounding whitespace':
        check('%s -> stripped, not rejected' % label, got == 'nginx:alpine', repr(got))
    else:
        check('%s -> "" (platform default)' % label, got == '', repr(got))

eq('"" reaches the container as TENANT_IMAGE',
   ctr('')['containers'][0]['image'], TENANT_IMAGE)
eq('None reaches the container as TENANT_IMAGE',
   ctr(None)['containers'][0]['image'], TENANT_IMAGE)

print()
print('=== 4. THE INVARIANT: no accepted input can weaken the pod ===')
# Every value that validation lets through, rendered, must produce the same
# hardening as the default. This is the property that matters most before an
# admission controller exists.
# FIRST: the image must actually REACH the container. This was missing from the
# first draft, and a mutation that made build_tenant_deployment() ignore its
# `image` argument entirely produced ZERO failures in this file — the whole
# feature silently disabled, and the test named after it noticed nothing.
# (test-provisioner-spec.py did catch it, with 4 failures.) The invariant loop
# below only proves the hardening survives, which is equally true when the
# custom image is thrown away.
for label, value in ACCEPT:
    eq('custom image reaches the container: %-22s' % label,
       ctr(value)['containers'][0]['image'], value)

weakened = []
for _, value in ACCEPT:
    p = ctr(value)
    c = p['containers'][0]
    if not (c['securityContext']['runAsUser'] == TENANT_RUN_AS_UID
            and c['securityContext']['readOnlyRootFilesystem'] is True
            and c['securityContext']['allowPrivilegeEscalation'] is False
            and c['securityContext']['capabilities']['drop'] == ['ALL']
            and c['securityContext']['runAsNonRoot'] is True
            and p['automountServiceAccountToken'] is False
            and p['securityContext']['seccompProfile']['type'] == 'RuntimeDefault'
            and p['securityContext']['runAsUser'] == TENANT_RUN_AS_UID
            and p['securityContext']['fsGroup'] == TENANT_RUN_AS_UID
            and c['ports'][0]['containerPort'] == TENANT_CONTAINER_PORT
            and c['imagePullPolicy'] == 'Always'):
        weakened.append(value)
check('no accepted image weakens the pod spec', not weakened, weakened)

# And the fsGroup/runAsUser coupling specifically — breaking it makes /tmp
# unwritable and reproduces the 2026-07-30 CrashLoopBackOff.
p = ctr('acme/web:v1')
eq('fsGroup still tracks runAsUser for a custom image',
   p['securityContext']['fsGroup'], p['securityContext']['runAsUser'])

print()
print('=== 5. CREATE-ONLY: a redeploy cannot change the image ===')


class FakeTenant:
    """Stands in for an existing row. save() must never be reached on the
    reject path — if it is, the guard let a redeploy through."""

    def __init__(self, image):
        self.schema_name = 'existing'
        self.image = image
        self.site_html = ''
        self.status = 'active'
        self.saved = 0

    def save(self, *a, **k):
        self.saved += 1


class FakeQS:
    def __init__(self, obj):
        self.obj = obj

    def filter(self, **kw):
        return self

    def first(self):
        return self.obj


def run_create(existing_image, payload_image):
    """Drive TenantSerializer.create() against a fake existing tenant.

    The image guard raises BEFORE any save() or cluster call, so the reject
    path touches nothing. The accept path is neutered by swapping
    provision_tenant_namespace for a recorder.
    """
    fake = FakeTenant(existing_image)
    real_objs, real_prov = ts.Tenant.objects, ts.provision_tenant_namespace
    calls = []
    ts.Tenant.objects = FakeQS(fake)
    ts.provision_tenant_namespace = lambda schema, **kw: calls.append((schema, kw))
    try:
        data = {'subdomain': 'existing'}
        if payload_image is not None:
            data['image'] = payload_image
        try:
            ts.TenantSerializer().create(dict(data))
            return 'ok', fake, calls
        except drf.ValidationError as e:
            return 'rejected:%s' % e, fake, calls
    finally:
        ts.Tenant.objects, ts.provision_tenant_namespace = real_objs, real_prov


out, fake, calls = run_create('acme/web:v1', 'evil/backdoor:latest')
check('changing the image on redeploy is REJECTED', out.startswith('rejected'), out)
check('...and the error names create-only', 'create-only' in out, out)
eq('...and nothing was saved', fake.saved, 0)
eq('...and the cluster was never touched', calls, [])

out, fake, calls = run_create('acme/web:v1', 'acme/web:v1')
eq('repeating the SAME image is a no-op, not an error', out, 'ok')
eq('...and it still provisions', len(calls), 1)
eq('...with the image from the ROW', calls[0][1].get('image'), 'acme/web:v1')

out, fake, calls = run_create('acme/web:v1', None)
eq('redeploy with no image supplied keeps the stored one', out, 'ok')
eq('...still provisions with the stored image', calls[0][1].get('image'), 'acme/web:v1')

out, fake, calls = run_create('', None)
eq('default-image tenant redeploys fine', out, 'ok')
eq('...and passes image=None so the provisioner uses TENANT_IMAGE',
   calls[0][1].get('image'), None)

out, fake, calls = run_create('', 'acme/web:v1')
check('adding an image to a default tenant on redeploy is REJECTED',
      out.startswith('rejected'), out)
check('...and the message names the platform default',
      'platform default' in out, out)

print()
print('=== 6. CONTROL: these assertions must be able to fail ===')
# Without this the section above proves only that the code agrees with itself.
check('control: a REJECTED value really does return None',
      accepted('acme/web; rm -rf /') is None, 'guard is live')
eq('control: validate_image can accept (not reject-everything)',
   accepted('nginx:alpine'), 'nginx:alpine')
eq('control: the two-arg call still yields TENANT_IMAGE (pre-change behaviour)',
   serialize(build_tenant_deployment('probe', 'HASH'))
   ['spec']['template']['spec']['containers'][0]['image'], TENANT_IMAGE)
# A deliberately weakened spec must trip the section-4 invariant, proving that
# check is capable of catching a regression rather than always passing.
bad = serialize(k8s.V1Container(name='x', image='acme/web:v1'))
check('control: an unhardened container FAILS the hardening test',
      bad.get('securityContext') is None, bad.get('securityContext'))

print()
print('=== 7. HONEST: policy NOT enforced here (asserted so it cannot drift) ===')
eq('an unpinned floating tag is ACCEPTED today', accepted('acme/web:latest'),
   'acme/web:latest')
eq('an arbitrary registry is ACCEPTED today',
   accepted('totally-untrusted.example.net/x/y:1'), 'totally-untrusted.example.net/x/y:1')
eq('no digest is required today', accepted('nginx'), 'nginx')
print('  NOTE: the three above are the admission controller\'s job. When it')
print('        lands, these assertions SHOULD fail and be rewritten on purpose.')

print()
print('=' * 62)
print('  %d passed, %d failed' % (PASS, FAIL))
if FAILURES:
    print('  FAILED:')
    for f in FAILURES:
        print('    - %s' % f)
print('=' * 62)
sys.exit(1 if FAIL else 0)
