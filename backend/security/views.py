import os
import shutil
import subprocess
from rest_framework.decorators import api_view, permission_classes
from accounts.permissions import IsSuperAdmin
from rest_framework.response import Response

SCRIPT = os.path.expanduser('~/nexus/security/simulate_attack.sh')
JAIL = 'nexus-honeypot'
FAIL2BAN_SOCK = '/var/run/fail2ban/fail2ban.sock'


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def simulate_attack(request):
    """Runs the REAL simulate_attack.sh against the honeypot on :2222.
    Real connection attempts -> honeypot logs -> fail2ban detects & bans ->
    events stream back over the existing ws/threat-feed/ WebSocket."""
    if not os.path.exists(SCRIPT):
        return Response({'ok': False, 'error': f'attack script not found at {SCRIPT}'}, status=200)
    try:
        # fire-and-forget: request returns immediately, the real events arrive via WebSocket
        subprocess.Popen(['bash', SCRIPT],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return Response({'ok': True, 'message': 'Real brute-force simulation launched against honeypot :2222. Watch the feed.'})
    except Exception as e:
        return Response({'ok': False, 'error': str(e)}, status=200)


@api_view(['GET'])
@permission_classes([IsSuperAdmin])
def status(request):
    """fail2ban ban counts for the honeypot jail.

    THIS USED TO LIE, AND IT LIED EVERY SINGLE TIME. The previous version was:

        try:
            r = subprocess.run(['fail2ban-client', 'status', 'nexus-honeypot'], ...)
            if r.returncode == 0:
                ...parse...
        except Exception:
            pass
        return Response({'ok': True, 'currently_banned': banned, ...})

    Two silent-failure paths, both returning ok:True with nulls:
      1. a bare `except Exception: pass` swallowing anything raised, and
      2. `if r.returncode == 0` quietly skipping the parse on a non-zero exit.

    Path 2 fired on EVERY call. `fail2ban-client` talks to
    /var/run/fail2ban/fail2ban.sock, which is srwx------ root:root, and this
    process runs as an unprivileged user — so it exits non-zero with
    "Permission denied to socket ... (you must be root)". This endpoint has
    therefore never once returned a real number, while reporting ok:True.
    Hard rule #2: a check that cannot fail proves nothing, and one that reports
    success over a permission error is worse than absent.

    Now: ok reflects whether the ANSWER IS KNOWN, and the real reason is
    returned when it is not. Same convention as the drift and posture
    endpoints. Callers must not read `currently_banned: null` as zero.
    """
    payload = {
        'jail': JAIL,
        'currently_banned': None,
        'total_banned': None,
        'privileged_gap': (
            'fail2ban-client requires root (%s is srwx------ root:root) and this '
            'process is unprivileged, so exact ban counts are not obtainable here. '
            'The unprivileged evidence that IS available — recent Ban/Found events '
            'from the readable log — is in /api/security/posture.' % FAIL2BAN_SOCK
        ),
    }

    if not shutil.which('fail2ban-client'):
        return Response({**payload, 'ok': False,
                         'error': 'fail2ban-client is not installed or not on PATH'})

    try:
        r = subprocess.run(['fail2ban-client', 'status', JAIL],
                           capture_output=True, text=True, timeout=8)
    except subprocess.TimeoutExpired:
        return Response({**payload, 'ok': False,
                         'error': 'fail2ban-client timed out after 8s'})
    except Exception as e:
        # Narrowed from a bare `except: pass`. It still catches broadly, because
        # subprocess can raise several unrelated OSErrors — but it REPORTS.
        return Response({**payload, 'ok': False,
                         'error': 'fail2ban-client failed: %s: %s' % (type(e).__name__, e)})

    if r.returncode != 0:
        # THE PATH THAT ALWAYS FIRES. Previously a silent skip.
        return Response({**payload, 'ok': False,
                         'error': 'fail2ban-client exited %d: %s'
                                  % (r.returncode,
                                     (r.stderr or r.stdout or '').strip()[:300] or 'no output')})

    banned = total = None
    for line in r.stdout.splitlines():
        try:
            if 'Currently banned' in line:
                banned = int(line.split(':')[-1].strip())
            elif 'Total banned' in line:
                total = int(line.split(':')[-1].strip())
        except ValueError:
            # Parsed the right line and it was not a number — say so rather
            # than leaving None, which would be indistinguishable from "the
            # command never ran".
            return Response({**payload, 'ok': False,
                             'error': 'unparseable fail2ban-client output: %r' % line.strip()})

    if banned is None and total is None:
        return Response({**payload, 'ok': False,
                         'error': 'fail2ban-client succeeded but reported neither '
                                  '"Currently banned" nor "Total banned" for jail %r' % JAIL})

    return Response({**payload, 'ok': True,
                     'currently_banned': banned, 'total_banned': total,
                     'privileged_gap': None})


@api_view(['GET'])
@permission_classes([IsSuperAdmin])
def posture(request):
    """Live status of the six defence layers rendered on /security.

    Those badges were hardcoded ACTIVE until 2026-08-07 — see
    security/posture.py for the full why and for the tier model.

    `ok` follows the drift endpoint's convention: it means THIS ANSWER IS
    TRUSTWORTHY, not that everything is green. A layer reporting `down` is a
    successful detection and still returns ok:true. ok:false is reserved for
    "the check apparatus itself failed", i.e. every single layer errored.
    """
    import time
    from . import posture as posture_mod

    layers = posture_mod.collect()
    errored = [l for l in layers if l['error']]

    payload = {
        'checked_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'read_only': True,
        'privileged': False,
        'tier_meaning': {
            'PROVEN': 'directly observed the control doing its job',
            'RUNNING': 'daemon is alive and holding its configuration',
            'CONFIGURED': 'intent is readable, runtime is not',
            'UNVERIFIABLE': 'the check cannot be performed right now',
        },
        'layers': layers,
        'summary': posture_mod.summarise(layers),
    }

    if len(errored) == len(layers) and layers:
        return Response({
            'ok': False,
            'error': 'every layer check failed — this is a fault in the checker, '
                     'not a reading of the platform. First error: %s' % errored[0]['error'],
            **payload,
        }, status=200)

    return Response({'ok': True, 'errored_layers': len(errored), **payload})
