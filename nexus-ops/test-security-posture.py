#!/usr/bin/env python3
"""
Failmodes test for backend/infra/security_posture.py.

WHY THIS EXISTS
---------------
The six /security badges were hardcoded ACTIVE for months and were right the
whole time, which is precisely why nobody noticed they were not checks. Wiring
them to real probes only helps if the probes can FAIL — and this project has
already been burned twice by checks that could not:

  - verify_secretkey.sh reported a successful rotation as a failure
  - the docker-exec password check passed for ANY password (pg_hba trust)
  - probe-isolation.sh reported ENFORCED against deleted tenants for days

So every check here is driven into its failure state and asserted to report it.
A check that has only ever been seen returning green is not yet trusted.

Run:  backend/venv/bin/python nexus-ops/test-security-posture.py
Exit: 0 all passed, 1 any failure.
"""

import os
import sys

sys.path.insert(0, '/home/orcab/nexus/backend')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nexus_core.settings')

import django                                        # noqa: E402
django.setup()

from infra import security_posture as sp             # noqa: E402

PASS = FAIL = 0
FAILURES = []


def check(label, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  PASS  %s' % label)
    else:
        FAIL += 1
        FAILURES.append(label)
        print('  FAIL  %s   %s' % (label, detail))


class patched:
    """Temporarily replace attributes on the module under test."""

    def __init__(self, **kw):
        self.kw = kw
        self.old = {}

    def __enter__(self):
        for k, v in self.kw.items():
            self.old[k] = getattr(sp, k)
            setattr(sp, k, v)
        return self

    def __exit__(self, *a):
        for k, v in self.old.items():
            setattr(sp, k, v)


print('=== 1. HONEYPOT ===')

with patched(_listening_on=lambda port: False):
    L = sp.check_honeypot()
    check('no listener -> status down (not ok)', L['status'] == 'down', L)
    check('no listener -> does NOT claim PROVEN', L['tier'] != sp.TIER_PROVEN, L['tier'])

with patched(_listening_on=lambda port: True):
    L = sp.check_honeypot()
    check('listener present -> ok', L['status'] == 'ok', L)
    check('listening tops out at RUNNING, never PROVEN',
          L['tier'] == sp.TIER_RUNNING, L['tier'])

# THE TRAP. nexus-honeypot is maxretry=3 findtime=60 with no ignoreip, so a
# connecting check bans this node against its own honeypot and then flaps its
# own badge. Prove we never open a socket.
import socket as _socket_mod                          # noqa: E402


class _ExplodingSocket:
    def __init__(self, *a, **k):
        raise AssertionError('security_posture opened a SOCKET — it must read '
                             '/proc/net/tcp passively, never connect to the honeypot')


_real_socket = _socket_mod.socket
_socket_mod.socket = _ExplodingSocket
try:
    L = sp.check_honeypot()
    check('honeypot check opens NO socket (cannot self-ban)', L['error'] is None, L['error'])
except AssertionError as e:
    check('honeypot check opens NO socket (cannot self-ban)', False, str(e))
finally:
    _socket_mod.socket = _real_socket

with patched(_read_lines=lambda p: []):
    port, src = sp._honeypot_port()
    check('unreadable jail.local -> port falls back AND says so',
          port == 2222 and 'DEFAULT' in src, (port, src))

print()
print('=== 2. FAIL2BAN ===')

with patched(_unit_active=lambda u: 'inactive', _enabled_jails=lambda: ['sshd'],
             _recent_fail2ban_activity=lambda: None):
    L = sp.check_fail2ban()
    check('unit inactive -> down', L['status'] == 'down', L)
    check('unit inactive -> never ok', L['status'] != 'ok', L)

with patched(_unit_active=lambda u: 'active', _enabled_jails=lambda: ['sshd', 'nexus-honeypot'],
             _recent_fail2ban_activity=lambda: None):
    L = sp.check_fail2ban()
    check('active + quiet log -> ok but only RUNNING',
          L['status'] == 'ok' and L['tier'] == sp.TIER_RUNNING, (L['status'], L['tier']))
    check('quiet is NOT reported as a failure', L['status'] == 'ok', L)
    check('jail count reaches the subtitle', '2 jails' in L['subtitle'], L['subtitle'])

with patched(_unit_active=lambda u: 'active', _enabled_jails=lambda: ['sshd'],
             _recent_fail2ban_activity=lambda: {'when': 'now', 'jail': 'sshd',
                                                'action': 'Ban', 'target': '1.2.3.4',
                                                'age_seconds': 30}):
    L = sp.check_fail2ban()
    check('recent ban -> PROVEN', L['tier'] == sp.TIER_PROVEN, L['tier'])

with patched(_unit_active=lambda u: 'active', _enabled_jails=lambda: ['sshd'],
             _recent_fail2ban_activity=lambda: {'when': 'old', 'jail': 'sshd',
                                                'action': 'Ban', 'target': '1.2.3.4',
                                                'age_seconds': 999999}):
    L = sp.check_fail2ban()
    check('STALE ban activity does NOT count as PROVEN',
          L['tier'] == sp.TIER_RUNNING, L['tier'])

with patched(_unit_active=lambda u: (_ for _ in ()).throw(RuntimeError('boom'))):
    L = sp.check_fail2ban()
    check('raising check reports error, stays unknown',
          L['error'] is not None and L['status'] == 'unknown', L)

print()
print('=== 3. UFW ===')

with patched(_unit_active=lambda u: 'inactive',
             _kv_file=lambda p, pre: {'ENABLED': 'yes', 'DEFAULT_INPUT_POLICY': 'DROP'}):
    L = sp.check_ufw()
    check('unit inactive -> down', L['status'] == 'down', L)

with patched(_unit_active=lambda u: 'active',
             _kv_file=lambda p, pre: {'ENABLED': 'no', 'DEFAULT_INPUT_POLICY': 'DROP'}):
    L = sp.check_ufw()
    check('ENABLED=no -> down even though unit is active', L['status'] == 'down', L)

with patched(_unit_active=lambda u: 'active',
             _kv_file=lambda p, pre: {'ENABLED': 'yes', 'DEFAULT_INPUT_POLICY': 'ACCEPT',
                                      'DEFAULT_FORWARD_POLICY': 'ACCEPT'}):
    L = sp.check_ufw()
    check('INPUT=ACCEPT -> degraded, NOT ok (subtitle claims deny-by-default)',
          L['status'] == 'degraded', L)

with patched(_unit_active=lambda u: 'active',
             _kv_file=lambda p, pre: {'ENABLED': 'yes', 'DEFAULT_INPUT_POLICY': 'DROP',
                                      'DEFAULT_FORWARD_POLICY': 'DROP'}):
    L = sp.check_ufw()
    check('enabled + DROP -> ok', L['status'] == 'ok', L)
    check('ufw never claims PROVEN (live rules are root-only)',
          L['tier'] != sp.TIER_PROVEN, L['tier'])
    check('ufw states its privileged gap', bool(L['privileged_gap']), L)

print()
print('=== 4. NETWORKPOLICY (the one that cannot reach PROVEN) ===')


def _kc(ns_out, np_out, rc=0):
    class R:
        returncode = rc
        stderr = 'simulated failure'

        def __init__(self, out):
            self.stdout = out

    def run(args, timeout=15):
        if 'ns' in args:
            return R(ns_out)
        return R(np_out)
    return run


with patched(_kubectl=_kc('tenant-a\n', 'tenant-a/a-deny\n')):
    L = sp.check_networkpolicy()
    check('1 tenant -> UNVERIFIABLE', L['tier'] == sp.TIER_UNVERIFIABLE, L['tier'])
    check('1 tenant -> status unknown, NOT ok', L['status'] == 'unknown', L['status'])
    check('1 tenant -> says why', 'cross-tenant' in L['detail'], L['detail'])

with patched(_kubectl=_kc('tenant-a\ntenant-b\n', 'tenant-a/a-deny\ntenant-b/b-deny\n')):
    L = sp.check_networkpolicy()
    check('2 tenants + both covered -> ok at CONFIGURED',
          L['status'] == 'ok' and L['tier'] == sp.TIER_CONFIGURED, (L['status'], L['tier']))
    check('2 tenants -> STILL never claims PROVEN', L['tier'] != sp.TIER_PROVEN, L['tier'])
    check('2 tenants -> says enforcement not probed',
          'not probed' in L['detail'].lower(), L['detail'])

with patched(_kubectl=_kc('tenant-a\ntenant-b\n', 'tenant-a/a-deny\n')):
    L = sp.check_networkpolicy()
    check('tenant with NO policy -> down', L['status'] == 'down', L)
    check('missing tenant is named', 'tenant-b' in L['detail'], L['detail'])

with patched(_kubectl=_kc('', '', rc=1)):
    L = sp.check_networkpolicy()
    check('kubectl failure -> error, never ok',
          L['error'] is not None and L['status'] != 'ok', L)

with patched(_kubectl=lambda *a, **k: None):
    L = sp.check_networkpolicy()
    check('kubectl missing -> error, never ok',
          L['error'] is not None and L['status'] != 'ok', L)

print()
print('=== 5. SCHEMA ISOLATION ===')

L = sp.check_schema_isolation()
check('live run does not error', L['error'] is None, L['error'])
check('live run is PROVEN tier', L['tier'] == sp.TIER_PROVEN, L['tier'])

print()
print('=== 6. TLS ===')

import json as _json                                  # noqa: E402


def _kc_json(payload, rc=0):
    class R:
        returncode = rc
        stderr = 'simulated failure'
        stdout = _json.dumps(payload)
    return lambda *a, **k: R()


def _cert(ns, name, ready, not_after='2027-01-01T00:00:00Z'):
    return {'metadata': {'namespace': ns, 'name': name},
            'status': {'conditions': [{'type': 'Ready', 'status': 'True' if ready else 'False'}],
                       'notAfter': not_after}}


with patched(_kubectl=_kc_json({'items': []})):
    L = sp.check_tls()
    check('zero certificates -> down', L['status'] == 'down', L)

with patched(_kubectl=_kc_json({'items': [_cert('t', 'a', True), _cert('t', 'b', False)]})):
    L = sp.check_tls()
    check('one cert NOT Ready -> degraded, not ok', L['status'] == 'degraded', L)
    check('the failing cert is named', 't/b' in L['detail'], L['detail'])

with patched(_kubectl=_kc_json({'items': [_cert('t', 'a', True)]})):
    L = sp.check_tls()
    check('all Ready -> ok', L['status'] == 'ok', L)

with patched(_kubectl=_kc_json({}, rc=1)):
    L = sp.check_tls()
    check('kubectl failure -> error, never ok',
          L['error'] is not None and L['status'] != 'ok', L)

print()
print('=== 7. AGGREGATION — must be pessimistic ===')

base = {'key': 'x', 'name': 'x', 'subtitle': '', 'detail': '', 'evidence': [],
        'error': None, 'privileged_gap': None}
mk = lambda st, tier: {**base, 'status': st, 'tier': tier}       # noqa: E731

s = sp.summarise([mk('ok', sp.TIER_PROVEN)] * 6)
check('all ok -> HEALTHY', s['verdict'] == 'HEALTHY', s)

s = sp.summarise([mk('ok', sp.TIER_PROVEN)] * 5 + [mk('unknown', sp.TIER_UNVERIFIABLE)])
check('one unknown -> ATTENTION (unknown is NEVER healthy)', s['verdict'] == 'ATTENTION', s)

s = sp.summarise([mk('ok', sp.TIER_PROVEN)] * 5 + [mk('down', sp.TIER_RUNNING)])
check('one down -> DEGRADED', s['verdict'] == 'DEGRADED', s)

s = sp.summarise([mk('ok', sp.TIER_RUNNING)] * 6)
check('proven count only counts PROVEN+ok', s['proven'] == 0, s)

print()
print('=== 8. ISOLATION — one broken check must not blank the others ===')


def _boom():
    raise RuntimeError('simulated total failure')


with patched(CHECKS=[_boom, sp.check_schema_isolation]):
    layers = sp.collect()
    check('raising check is captured, not dropped', len(layers) == 2, len(layers))
    check('raising check reports its error', layers[0]['error'] is not None, layers[0])
    check('the other check still ran', layers[1]['status'] != 'unknown', layers[1])

print()
print('=== 9. EVERY LAYER STARTS UNKNOWN (must EARN a better status) ===')
L = sp._layer('k', 'n', 's')
check('_layer defaults to unknown', L['status'] == 'unknown', L)
check('_layer defaults to UNVERIFIABLE', L['tier'] == sp.TIER_UNVERIFIABLE, L)

print()
print('=' * 62)
print('  %d passed, %d failed' % (PASS, FAIL))
if FAILURES:
    print('  FAILED:')
    for f in FAILURES:
        print('    - %s' % f)
print('=' * 62)
sys.exit(1 if FAIL else 0)
