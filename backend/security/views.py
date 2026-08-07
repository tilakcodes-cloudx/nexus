import os
import subprocess
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

SCRIPT = os.path.expanduser('~/nexus/security/simulate_attack.sh')


@api_view(['POST'])
@permission_classes([AllowAny])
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
@permission_classes([AllowAny])
def status(request):
    """Best-effort fail2ban status for the honeypot jail (banned count)."""
    banned = None
    total = None
    try:
        r = subprocess.run(['fail2ban-client', 'status', 'nexus-honeypot'],
                           capture_output=True, text=True, timeout=8)
        if r.returncode == 0:
            for line in r.stdout.splitlines():
                if 'Currently banned' in line:
                    banned = int(line.split(':')[-1].strip())
                if 'Total banned' in line:
                    total = int(line.split(':')[-1].strip())
    except Exception:
        pass
    return Response({'ok': True, 'currently_banned': banned, 'total_banned': total})


@api_view(['GET'])
@permission_classes([AllowAny])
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
