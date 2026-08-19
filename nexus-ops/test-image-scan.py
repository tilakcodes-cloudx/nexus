#!/usr/bin/env python3
"""
Branch test for backend/tenants/image_scan.py — the B3 image scan gate.

WHY THIS EXISTS: the gate decides whether a tenant-supplied image reaches the
cluster. Its dangerous failure is not a crash, it is a quiet PASS — a stale
database, a scanner that could not run, an unparseable report, all of which have
an obvious-looking "just admit it" branch. This project has been bitten by that
shape four times now (verify_secretkey.sh, the docker-exec password check,
probe-isolation.sh's false green, /api/security/status). So every refusal path
is driven here, and §9 runs PERMISSIVE VARIANTS of the real logic and asserts
they return the WRONG answer — without that, a suite like this can pass
vacuously against a gate that never says no.

The Trivy reports are recorded from real scans on this node (2026-08-19):
python:3.9-slim 7 CRITICAL / 47 HIGH, nginx-unprivileged:alpine 0/0.

Run:  backend/venv/bin/python nexus-ops/test-image-scan.py     Exit: 0 pass, 1 fail
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, '/home/orcab/nexus/backend')
from tenants import image_scan as S  # noqa: E402

PASS = FAIL = 0
FAILURES = []


def check(label, cond, got=None):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  PASS  %s' % label)
    else:
        FAIL += 1
        FAILURES.append('%s (got %r)' % (label, got))
        print('  FAIL  %s   got=%r' % (label, got))


def eq(label, actual, expected):
    check(label, actual == expected, actual)


def raises(label, exc_type, fn, *a, **kw):
    """Assert fn raises. Returns the exception so the MESSAGE can be asserted too —
    a refusal that does not say why is only half a refusal."""
    try:
        fn(*a, **kw)
    except exc_type as exc:
        check(label, True)
        return exc
    except Exception as exc:  # noqa: BLE001
        check(label, False, 'raised %s: %s' % (type(exc).__name__, exc))
        return None
    check(label, False, 'did not raise')
    return None


def vuln(vid, sev, fixed=None, pkg='libfoo', installed='1.0'):
    v = {'VulnerabilityID': vid, 'Severity': sev, 'PkgName': pkg,
         'InstalledVersion': installed}
    if fixed:
        v['FixedVersion'] = fixed
    return v


def report(vulns, digest='nginx@sha256:' + 'a' * 64, artifact='test:tag'):
    return {
        'ArtifactName': artifact,
        'Results': [{'Target': 'x', 'Vulnerabilities': vulns}],
        'Metadata': {'RepoDigests': [digest] if digest else []},
    }


# Recorded from the real scans that set this gate's calibration.
CLEAN = report([], digest='nginxinc/nginx-unprivileged@sha256:' + 'd' * 64)
PYTHON_39 = report(
    [vuln('CVE-2023-%04d' % i, 'CRITICAL', fixed='2.0') for i in range(3)]
    + [vuln('CVE-2024-%04d' % i, 'CRITICAL') for i in range(4)]
    + [vuln('CVE-2022-%04d' % i, 'HIGH', fixed='3.0') for i in range(34)]
    + [vuln('CVE-2021-%04d' % i, 'HIGH') for i in range(13)],
    artifact='python:3.9-slim')

print('=== 1. THE CALIBRATION — fixable CRITICAL blocks, nothing else does ===')
v = S.classify(CLEAN)
eq('clean image is not blocked', v['blocked'], False)
eq('clean image has no blocking findings', v['blocking'], [])
check('clean summary says passed', v['summary'].startswith('passed'), v['summary'])

v = S.classify(PYTHON_39)
eq('python:3.9-slim IS blocked', v['blocked'], True)
eq('only the 3 FIXABLE criticals block', len(v['blocking']), 3)
eq('all 7 criticals are counted', v['counts']['CRITICAL'], 7)
eq('fixable criticals counted separately', v['fixable_counts']['CRITICAL'], 3)
eq('all 47 highs are counted', v['counts']['HIGH'], 47)
check('every blocking finding is CRITICAL',
      all(f['severity'] == 'CRITICAL' for f in v['blocking']), v['blocking'])
check('every blocking finding has a fix',
      all(f['fixed'] != '(no fix available)' for f in v['blocking']), v['blocking'])

print()
print('=== 2. HIGH is reported, never blocking ===')
v = S.classify(report([vuln('CVE-1', 'HIGH', fixed='9.9')] * 1))
eq('a fixable HIGH does not block', v['blocked'], False)
eq('but it is counted', v['counts']['HIGH'], 1)
eq('and counted as fixable', v['fixable_counts']['HIGH'], 1)

print()
print('=== 3. an UNFIXABLE critical is reported, not blocking ===')
v = S.classify(report([vuln('CVE-2', 'CRITICAL')]))
eq('unfixable critical does not block', v['blocked'], False)
eq('it is still counted', v['counts']['CRITICAL'], 1)
eq('and marked as having no fixable count', v['fixable_counts'].get('CRITICAL', 0), 0)
check('summary shows 1 critical, 0 fixable', '(0 fixable)' in v['summary'], v['summary'])

print()
print('=== 4. the digest is extracted, and its ABSENCE is an error not a blank ===')
v = S.classify(CLEAN)
check('digest resolved from RepoDigests', v['resolved'].startswith('nginxinc/'), v['resolved'])
v = S.classify(report([], digest=None))
eq('no digest -> empty, for scan_image to reject', v['resolved'], '')

print()
print('=== 5. REFERENCE GUARD — argv safety, refuses rather than normalises ===')
for label, bad in [
    ('leading dash (would become a Trivy flag)', '-o/etc/passwd'),
    ('shell metacharacter', 'nginx;whoami'),
    ('backtick', 'nginx`id`'),
    ('embedded space', 'nginx alpine'),
    ('newline', 'nginx\nalpine'),
    ('uppercase repository', 'NGINX:alpine'),
    ('empty', ''),
    ('over-length', 'a/' + 'b' * 600),
]:
    raises('rejects %s' % label, S.ImageScanError, S._guard_reference, bad)
raises('rejects a non-string', S.ImageScanError, S._guard_reference, 123)
eq('accepts a plain name', S._guard_reference('nginx'), 'nginx')
eq('accepts registry/name:tag', S._guard_reference('ghcr.io/a/b:1.2'), 'ghcr.io/a/b:1.2')
eq('accepts a digest reference',
   S._guard_reference('nginx@sha256:' + 'c' * 64), 'nginx@sha256:' + 'c' * 64)
eq('strips surrounding whitespace', S._guard_reference('  nginx  '), 'nginx')

print()
print('=== 6. DB STALENESS is a refusal, not a warning ===')
tmp = tempfile.mkdtemp()
dbdir = os.path.join(tmp, 'db')
os.makedirs(dbdir)
meta = os.path.join(dbdir, 'metadata.json')
now = datetime(2026, 8, 19, 20, 0, 0, tzinfo=timezone.utc)


def write_meta(next_update):
    with open(meta, 'w') as fh:
        json.dump({'Version': 2, 'NextUpdate': next_update}, fh)


write_meta((now + timedelta(hours=5)).isoformat().replace('+00:00', 'Z'))
check('a fresh DB passes', S.assert_db_fresh(tmp, now=now) is not None)

write_meta((now - timedelta(hours=9)).isoformat().replace('+00:00', 'Z'))
exc = raises('an EXPIRED DB refuses', S.ImageScanError, S.assert_db_fresh, tmp, now=now)
if exc:
    check('the refusal says STALE', 'STALE' in str(exc), str(exc))
    check('and explains why it matters', 'never heard of' in str(exc), str(exc))
    check('and names the hours', '9.0 hours' in str(exc), str(exc))

# Trivy writes nanosecond precision; datetime.fromisoformat rejects it on older
# Pythons. A crash here would surface as an UNKNOWN and block every create.
write_meta('2026-08-20T19:01:58.382134067Z')
check('nanosecond RFC3339 parses (real Trivy format)',
      S.assert_db_fresh(tmp, now=now) is not None)

write_meta('not-a-date')
raises('unparseable NextUpdate refuses', S.ImageScanError, S.assert_db_fresh, tmp, now=now)
with open(meta, 'w') as fh:
    json.dump({'Version': 2}, fh)
raises('missing NextUpdate refuses', S.ImageScanError, S.assert_db_fresh, tmp, now=now)
with open(meta, 'w') as fh:
    fh.write('{ truncated')
raises('truncated metadata refuses', S.ImageScanError, S.assert_db_fresh, tmp, now=now)
os.remove(meta)
exc = raises('a MISSING DB refuses', S.ImageScanError, S.assert_db_fresh, tmp, now=now)
if exc:
    check('and says how to populate it', 'trivy-db-refresh' in str(exc), str(exc))

print()
print('=== 7. a malformed report is UNKNOWN, never clean ===')
raises('a list instead of an object', S.ImageScanError, S.classify, [])
raises('a string instead of an object', S.ImageScanError, S.classify, 'ok')
v = S.classify({'Results': None, 'Metadata': {'RepoDigests': ['x@sha256:' + 'e' * 64]}})
eq('Results:null is treated as no findings, not as an error', v['blocked'], False)
v = S.classify({'Results': [{'Vulnerabilities': None}],
                'Metadata': {'RepoDigests': ['x@sha256:' + 'e' * 64]}})
eq('Vulnerabilities:null likewise', v['blocked'], False)

print()
print('=== 8. the 400 body names the CVEs and what to do ===')
body = S.format_rejection('python:3.9-slim', S.classify(PYTHON_39))
check('names the image', 'python:3.9-slim' in body, body[:80])
check('states the blocking count', '3 blocking finding(s)' in body, body[:200])
check('names a CVE id', 'CVE-2023-0000' in body, body[:400])
check('gives the fixed version', 'fixed in 2.0' in body, body[:400])
check('reports the full result including non-blocking findings',
      'Full scan result: CRITICAL 7 (3 fixable), HIGH 47 (34 fixable)' in body, body)
check('does not contradict itself by calling that line BLOCKED',
      'Full scan result: BLOCKED' not in body, body)
check('explains why unfixable does not block', 'cannot act on' in body, body)
check('offers the escape hatch', 'platform default' in body, body)

print()
print('=== 9. CONTROLS — permissive variants must return the WRONG answer ===')
# Without these, every assertion above could pass against a gate that never says
# no. Each control re-runs the REAL classifier with one policy knob relaxed and
# asserts the verdict flips — proving the assertions above are load-bearing.

v = S.classify(PYTHON_39, blocking_severities=frozenset())
check('control: with nothing blocking, python:3.9-slim is ADMITTED',
      v['blocked'] is False, v['blocked'])

v = S.classify(PYTHON_39, block_only_if_fixable=False)
check('control: ignoring FixedVersion blocks all 7 criticals, not 3',
      len(v['blocking']) == 7, len(v['blocking']))

v = S.classify(PYTHON_39, blocking_severities=frozenset({'CRITICAL', 'HIGH'}))
check('control: the CI IaC split would block 37, i.e. refuse ordinary images',
      len(v['blocking']) == 37, len(v['blocking']))

v = S.classify(CLEAN, blocking_severities=frozenset({'CRITICAL', 'HIGH'}))
check('control: even the strictest split still admits the platform default',
      v['blocked'] is False, v['blocked'])

# The shipped policy is the one asserted at the top. If someone changes the
# constants, these two fail and the change has to be deliberate.
eq('shipped policy blocks CRITICAL only', sorted(S.BLOCKING_SEVERITIES), ['CRITICAL'])
eq('shipped policy blocks only fixable', S.BLOCK_ONLY_IF_FIXABLE, True)

print()
print('=== 10. scan_image refuses when the scanner cannot run ===')
# Never reaches docker: the guard and the DB check run first, in that order.
raises('bad reference refuses before any subprocess',
       S.ImageScanError, S.scan_image, 'nginx;id', cache_dir=tmp)
raises('missing DB refuses before any subprocess',
       S.ImageScanError, S.scan_image, 'nginx', cache_dir=tmp)

print()
print('=' * 62)
print('  %d passed, %d failed' % (PASS, FAIL))
if FAILURES:
    print('  FAILED:')
    for f in FAILURES:
        print('    - %s' % f)
print('=' * 62)
sys.exit(1 if FAIL else 0)
