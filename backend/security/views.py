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
