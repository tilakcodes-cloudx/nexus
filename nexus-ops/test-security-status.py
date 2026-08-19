#!/usr/bin/env python3
"""
Failmodes test for backend/security/views.py :: status().

WHY THIS EXISTS
---------------
The endpoint used to be:

    banned = total = None
    try:
        r = subprocess.run(['fail2ban-client', 'status', 'nexus-honeypot'], ...)
        if r.returncode == 0:
            ...parse...
    except Exception:
        pass
    return Response({'ok': True, 'currently_banned': banned, 'total_banned': total})

Two silent-failure paths, both returning ok:True with nulls: the bare
`except Exception: pass`, and the `if r.returncode == 0` that quietly skips the
parse on a non-zero exit. The second one fired on EVERY call — fail2ban-client
needs root for /var/run/fail2ban/fail2ban.sock and this process is unprivileged
— so the endpoint had never once returned a real number while reporting success.

A fix here is only worth anything if the reporting path can actually FAIL, so
every failure mode below is driven into its failure state and asserted to report
it. Section 8 is the control: it runs the OLD implementation against the exact
condition that fires in production and proves it returns ok:True, so this test is
known capable of catching the regression it guards. A check that has only ever
been seen returning green is not yet trusted — same discipline as
test-security-posture.py and test-probe-classifier.sh.

Run:  backend/venv/bin/python nexus-ops/test-security-status.py
Exit: 0 all passed, 1 any failure.
"""

import os
import subprocess
import sys

sys.path.insert(0, '/home/orcab/nexus/backend')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nexus_core.settings')

import django                                          # noqa: E402
django.setup()

from rest_framework.test import APIRequestFactory      # noqa: E402
from security import views as sv                       # noqa: E402

PASS = FAIL = 0
FAILURES = []
RF = APIRequestFactory()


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
            self.old[k] = getattr(sv, k)
            setattr(sv, k, v)
        return self

    def __exit__(self, *a):
        for k, v in self.old.items():
            setattr(sv, k, v)


def err(d):
    """Read the error field defensively.

    The buggy implementation returns no 'error' key at all, so a direct
    d['error'] makes this test die with KeyError on the first assertion and
    hide every remaining failure. A failmode test must survive the failure it
    is testing for.
    """
    return d.get('error') or ''


def call_status():
    """Invoke the real DRF view and return its response payload."""
    return sv.status(RF.get('/api/security/status')).data


class FakeRun:
    """Stand-in for subprocess.CompletedProcess."""

    def __init__(self, returncode=0, stdout='', stderr=''):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def runner(**kw):
    return lambda *a, **k: FakeRun(**kw)


def raiser(exc):
    def _r(*a, **k):
        raise exc
    return _r


# Real fail2ban-client output shape, for the success cases.
GOOD_OUT = (
    'Status for the jail: nexus-honeypot\n'
    '|- Filter\n'
    '|  |- Currently failed: 0\n'
    '|  `- Total failed: 12\n'
    '`- Actions\n'
    '   |- Currently banned: 3\n'
    '   `- Total banned: 47\n'
)

# The exact stderr the live node produces. Captured 2026-08-19 from
# curl localhost:8000/api/security/status.
PERM_DENIED = ('2026-08-19 12:09:01,157 fail2ban [12387]: ERROR   Permission '
               'denied to socket: /var/run/fail2ban/fail2ban.sock, (you must be root)')

fake_which = lambda name: '/usr/bin/fail2ban-client'    # noqa: E731

print('=== 1. THE PATH THAT ALWAYS FIRES: non-zero exit (permission denied) ===')

with patched(shutil=type('S', (), {'which': staticmethod(fake_which)}),
             subprocess=type('P', (), {
                 'run': staticmethod(runner(returncode=255, stderr=PERM_DENIED)),
                 'TimeoutExpired': subprocess.TimeoutExpired})):
    d = call_status()
    check('non-zero exit -> ok:False (was ok:True)', d['ok'] is False, d)
    check('non-zero exit -> reports the exit code', '255' in err(d), err(d))
    check('non-zero exit -> surfaces the REAL reason (root/socket)',
          'must be root' in err(d) and 'sock' in err(d), err(d))
    check('non-zero exit -> counts stay null, never 0',
          d['currently_banned'] is None and d['total_banned'] is None, d)
    check('non-zero exit -> states the privileged gap', bool(d.get('privileged_gap')), d)
    check('privileged gap points at the endpoint that CAN answer',
          'posture' in (d.get('privileged_gap') or ''), d.get('privileged_gap'))

print()
print('=== 2. BINARY ABSENT ===')

with patched(shutil=type('S', (), {'which': staticmethod(lambda n: None)})):
    d = call_status()
    check('fail2ban-client not on PATH -> ok:False', d['ok'] is False, d)
    check('says it is not installed', 'not installed' in err(d), err(d))
    check('counts null', d['currently_banned'] is None, d)

print()
print('=== 3. TIMEOUT ===')

with patched(shutil=type('S', (), {'which': staticmethod(fake_which)}),
             subprocess=type('P', (), {
                 'run': staticmethod(raiser(subprocess.TimeoutExpired('fail2ban-client', 8))),
                 'TimeoutExpired': subprocess.TimeoutExpired})):
    d = call_status()
    check('timeout -> ok:False (was swallowed by except: pass)', d['ok'] is False, d)
    check('timeout -> names the timeout', 'timed out' in err(d), err(d))
    check('timeout -> counts null', d['total_banned'] is None, d)

print()
print('=== 4. RAISING subprocess (OSError family) ===')

for exc in (FileNotFoundError('no such file'),
            PermissionError('denied'),
            OSError('generic oserror')):
    with patched(shutil=type('S', (), {'which': staticmethod(fake_which)}),
                 subprocess=type('P', (), {
                     'run': staticmethod(raiser(exc)),
                     'TimeoutExpired': subprocess.TimeoutExpired})):
        d = call_status()
        check('%s -> ok:False' % type(exc).__name__, d['ok'] is False, d)
        check('%s -> error names the exception type' % type(exc).__name__,
              type(exc).__name__ in err(d), err(d))

print()
print('=== 5. SUCCESS PATH (must still work — a fix that only ever fails is useless) ===')

with patched(shutil=type('S', (), {'which': staticmethod(fake_which)}),
             subprocess=type('P', (), {
                 'run': staticmethod(runner(returncode=0, stdout=GOOD_OUT)),
                 'TimeoutExpired': subprocess.TimeoutExpired})):
    d = call_status()
    check('valid output -> ok:True', d['ok'] is True, d)
    check('parses Currently banned', d['currently_banned'] == 3, d)
    check('parses Total banned', d['total_banned'] == 47, d)
    check('does NOT confuse "Currently failed" with "Currently banned"',
          d['currently_banned'] == 3, d)
    check('does NOT confuse "Total failed" (12) with "Total banned" (47)',
          d['total_banned'] == 47, d)
    check('success clears the privileged gap', d.get('privileged_gap') is None, d)

print()
print('=== 6. SUCCEEDED BUT THE OUTPUT IS WRONG (rc=0 is not proof of an answer) ===')

with patched(shutil=type('S', (), {'which': staticmethod(fake_which)}),
             subprocess=type('P', (), {
                 'run': staticmethod(runner(returncode=0, stdout='|- Currently banned: nope\n')),
                 'TimeoutExpired': subprocess.TimeoutExpired})):
    d = call_status()
    check('unparseable count -> ok:False, not silent null', d['ok'] is False, d)
    check('unparseable count -> quotes the offending line',
          'nope' in err(d), err(d))

with patched(shutil=type('S', (), {'which': staticmethod(fake_which)}),
             subprocess=type('P', (), {
                 'run': staticmethod(runner(returncode=0, stdout='Status for the jail: other\n')),
                 'TimeoutExpired': subprocess.TimeoutExpired})):
    d = call_status()
    check('rc=0 but neither count present -> ok:False', d['ok'] is False, d)
    check('says which jail it asked about', 'nexus-honeypot' in err(d), err(d))

with patched(shutil=type('S', (), {'which': staticmethod(fake_which)}),
             subprocess=type('P', (), {
                 'run': staticmethod(runner(returncode=0, stdout='')),
                 'TimeoutExpired': subprocess.TimeoutExpired})):
    d = call_status()
    check('rc=0 with EMPTY stdout -> ok:False', d['ok'] is False, d)

print()
print('=== 7. THE INVARIANT: ok:True and a null count must never coexist ===')
# This is the shape of the original bug, independent of which path produced it.
# Sweeping every scenario means a future refactor cannot reintroduce it quietly
# through some path nobody thought to test individually.
SCENARIOS = [
    ('perm denied', dict(returncode=255, stderr=PERM_DENIED), None),
    ('exit 1 no output', dict(returncode=1), None),
    ('jail not found', dict(returncode=255, stderr='NOK: unknown jail'), None),
    ('empty stdout rc=0', dict(returncode=0, stdout=''), None),
    ('garbage rc=0', dict(returncode=0, stdout='wat\n'), None),
    ('partial: only Total', dict(returncode=0, stdout='`- Total banned: 5\n'), None),
    ('good', dict(returncode=0, stdout=GOOD_OUT), None),
]
violations = []
for label, kw, _ in SCENARIOS:
    with patched(shutil=type('S', (), {'which': staticmethod(fake_which)}),
                 subprocess=type('P', (), {
                     'run': staticmethod(runner(**kw)),
                     'TimeoutExpired': subprocess.TimeoutExpired})):
        d = call_status()
        if d['ok'] and (d['currently_banned'] is None and d['total_banned'] is None):
            violations.append(label)
check('no scenario returns ok:True with both counts null', not violations, violations)

# And the converse: ok:False must always carry a reason. An unexplained failure
# is only marginally better than a silent one.
missing_reason = []
for label, kw, _ in SCENARIOS:
    with patched(shutil=type('S', (), {'which': staticmethod(fake_which)}),
                 subprocess=type('P', (), {
                     'run': staticmethod(runner(**kw)),
                     'TimeoutExpired': subprocess.TimeoutExpired})):
        d = call_status()
        if not d['ok'] and not d.get('error'):
            missing_reason.append(label)
check('every ok:False carries a non-empty error', not missing_reason, missing_reason)

# 'partial: only Total' is a real answer, not a failure — one count is knowable.
with patched(shutil=type('S', (), {'which': staticmethod(fake_which)}),
             subprocess=type('P', (), {
                 'run': staticmethod(runner(returncode=0, stdout='`- Total banned: 5\n')),
                 'TimeoutExpired': subprocess.TimeoutExpired})):
    d = call_status()
    check('one count present -> ok:True with the other explicitly null',
          d['ok'] is True and d['total_banned'] == 5 and d['currently_banned'] is None, d)

print()
print('=== 8. CONTROL — prove the OLD implementation really did lie ===')
# Without this, a passing test above proves only that the NEW code is consistent
# with itself. This drives the ORIGINAL code, verbatim, through the exact
# condition that fires on this node every single call.


def old_status(run):
    """The pre-fix implementation, transcribed from git history."""
    banned = None
    total = None
    try:
        r = run(['fail2ban-client', 'status', 'nexus-honeypot'],
                capture_output=True, text=True, timeout=8)
        if r.returncode == 0:
            for line in r.stdout.splitlines():
                if 'Currently banned' in line:
                    banned = int(line.split(':')[-1].strip())
                if 'Total banned' in line:
                    total = int(line.split(':')[-1].strip())
    except Exception:
        pass
    return {'ok': True, 'currently_banned': banned, 'total_banned': total}


old = old_status(runner(returncode=255, stderr=PERM_DENIED))
check('OLD: permission denied -> claims ok:True   <-- THE BUG',
      old['ok'] is True, old)
check('OLD: permission denied -> null counts alongside ok:True',
      old['currently_banned'] is None and old['total_banned'] is None, old)
check('OLD: the real reason is nowhere in the response',
      'error' not in old, old)

old = old_status(raiser(OSError('boom')))
check('OLD: raising subprocess -> still ok:True (except: pass)', old['ok'] is True, old)

# And the same two conditions through the NEW code, side by side.
with patched(shutil=type('S', (), {'which': staticmethod(fake_which)}),
             subprocess=type('P', (), {
                 'run': staticmethod(runner(returncode=255, stderr=PERM_DENIED)),
                 'TimeoutExpired': subprocess.TimeoutExpired})):
    new = call_status()
check('NEW: same condition -> ok:False with the reason',
      new['ok'] is False and 'must be root' in err(new), new)

print()
print('=== 9. SOURCE-LEVEL GUARD ===')
# The specific construct that caused this. Comments legitimately quote the old
# code to explain the bug, so strip them first — same rule as
# test-probe-classifier.sh: fiction may be DESCRIBED, never USED.
import ast                                             # noqa: E402

tree = ast.parse(open('/home/orcab/nexus/backend/security/views.py').read())
fn = next(n for n in ast.walk(tree)
          if isinstance(n, ast.FunctionDef) and n.name == 'status')
body = fn.body[1:] if (isinstance(fn.body[0], ast.Expr)
                       and isinstance(fn.body[0].value, ast.Constant)
                       and isinstance(fn.body[0].value.value, str)) else fn.body
code = '\n'.join(ast.unparse(n) for n in body)

# A handler whose entire body is `pass` — the construct that caused this.
swallowers = [h for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Try)
              for h in n.handlers
              if all(isinstance(s, ast.Pass) for s in h.body)]
check('no exception handler in status() swallows silently (body == pass)',
      not swallowers, [ast.unparse(h) for h in swallowers])

bare = [h for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Try)
        for h in n.handlers if h.type is None]
check('no bare `except:` in status()', not bare, [ast.unparse(h) for h in bare])

# Every `except` must lead to a Response, not fall through to the shared tail.
check('status() has no unconditional ok:True tail',
      "'ok': True, 'currently_banned': banned, 'total_banned': total}" not in code, '')

print()
print('=' * 62)
print('  %d passed, %d failed' % (PASS, FAIL))
if FAILURES:
    print('  FAILED:')
    for f in FAILURES:
        print('    - %s' % f)
print('=' * 62)
sys.exit(1 if FAIL else 0)
