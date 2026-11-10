import json
import shlex
import subprocess
from rest_framework.decorators import api_view, permission_classes
from accounts.permissions import IsSuperAdmin
from rest_framework.response import Response

# read-only commands only. Anything not here is refused.
ALLOWED = {
    'docker ps', 'docker ps -a', 'docker stats --no-stream', 'docker images',
    'kubectl get pods -A', 'kubectl get pods', 'kubectl get nodes',
    'kubectl get hpa -A', 'kubectl get svc -A', 'kubectl get ns',
    'kubectl top nodes', 'kubectl top pods -A',
    'whoami', 'uptime', 'hostname', 'date', 'ls',
}
ALIASES = {
    'docker stats': 'docker stats --no-stream',
    'kubectl get pods -a': 'kubectl get pods -A',
    'k get pods': 'kubectl get pods -A',
}


def _run(args, timeout=12):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except Exception as e:
        return None


@api_view(['GET'])
@permission_classes([IsSuperAdmin])
def list_containers(request):
    """Real `docker ps` + `docker stats`, merged into cards."""
    stats = {}
    st = _run(['docker', 'stats', '--no-stream', '--format', '{{json .}}'])
    if st and st.returncode == 0:
        for line in st.stdout.strip().splitlines():
            try:
                d = json.loads(line)
                stats[d.get('Name', '')] = {'cpu': d.get('CPUPerc', '-'), 'mem': d.get('MemPerc', '-'), 'memuse': d.get('MemUsage', '-')}
            except Exception:
                pass

    containers = []
    ps = _run(['docker', 'ps', '--format', '{{json .}}'])
    if ps and ps.returncode == 0:
        for line in ps.stdout.strip().splitlines():
            try:
                d = json.loads(line)
                name = d.get('Names', '')
                s = stats.get(name, {})
                containers.append({
                    'id': (d.get('ID', '') or '')[:12],
                    'name': name,
                    'image': d.get('Image', ''),
                    'status': d.get('Status', ''),
                    'state': d.get('State', 'running'),
                    'ports': d.get('Ports', '') or '-',
                    'cpu': s.get('cpu', '-'),
                    'mem': s.get('mem', '-'),
                    'memuse': s.get('memuse', '-'),
                })
            except Exception:
                pass
    ok = ps is not None and ps.returncode == 0
    err = None
    if not ok and ps is not None:
        err = ps.stderr.strip()
        if 'permission denied' in (err or '').lower():
            err = 'docker permission denied for this user (add to docker group, or run uvicorn as a docker-capable user)'
    return Response({'ok': ok, 'containers': containers, 'count': len(containers), 'error': err})


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def exec_command(request):
    """Runs ONLY whitelisted read-only commands. Everything else is refused."""
    raw = (request.data.get('command') or '').strip()
    cmd = ' '.join(raw.split())  # normalize whitespace
    low = cmd.lower()
    if low == 'clear':
        return Response({'ok': True, 'clear': True})
    if low == 'help':
        return Response({'ok': True, 'output': 'read-only demo shell. allowed:\n  ' + '\n  '.join(sorted(ALLOWED))})
    cmd = ALIASES.get(low, cmd)
    if cmd not in ALLOWED:
        return Response({'ok': False, 'output': f"\u2717 command not allowed: {raw}\n  this is a read-only demo shell (safety). type 'help' for allowed commands."})
    r = _run(shlex.split(cmd))
    if r is None:
        return Response({'ok': False, 'output': 'command timed out or failed to run'})
    out = r.stdout if r.returncode == 0 else (r.stderr or r.stdout)
    return Response({'ok': r.returncode == 0, 'output': out.rstrip() or '(no output)'})
