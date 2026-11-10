import json
import shlex
import subprocess
from rest_framework.decorators import api_view, permission_classes
from accounts.permissions import IsSuperAdmin
from rest_framework.response import Response

# read-only commands only. Anything not here is refused.
ALLOWED = {
    'kubectl get pods -A', 'kubectl get pods', 'kubectl get nodes',
    'kubectl get hpa -A', 'kubectl get svc -A', 'kubectl get ns',
    'kubectl top nodes', 'kubectl top pods -A',
    'whoami', 'uptime', 'hostname', 'date', 'ls',
}
ALIASES = {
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
    """Every pod in the cluster as a card: `kubectl get pods -A` for state, `kubectl top pods -A` for usage."""
    usage = {}
    top = _run(['kubectl', 'top', 'pods', '-A', '--no-headers'])
    if top and top.returncode == 0:
        for line in top.stdout.strip().splitlines():
            parts = line.split()
            if len(parts) >= 4:
                usage[(parts[0], parts[1])] = {'cpu': parts[2], 'memuse': parts[3]}
    ps = _run(['kubectl', 'get', 'pods', '-A', '-o', 'json'])
    if ps is None or ps.returncode != 0:
        err = ps.stderr.strip() if ps is not None else 'kubectl did not run'
        return Response({'ok': False, 'containers': [], 'count': 0, 'error': err})
    containers = []
    for p in json.loads(ps.stdout).get('items', []):
        ns, name = p['metadata']['namespace'], p['metadata']['name']
        phase = p['status'].get('phase', 'Unknown')
        cs = p['status'].get('containerStatuses') or []
        u = usage.get((ns, name), {})
        containers.append({
            'id': name[-12:],
            'name': '%s/%s' % (ns, name),
            'image': ', '.join(c['image'] for c in p['spec'].get('containers', [])),
            'status': '%s, %d/%d ready, %d restarts' % (
                phase, sum(1 for c in cs if c.get('ready')), len(cs), sum(c.get('restartCount', 0) for c in cs)),
            'state': phase.lower(),
            'ports': '-',
            'node': p['spec'].get('nodeName', '-'),
            'cpu': u.get('cpu', '-'),
            'mem': '-',
            'memuse': u.get('memuse', '-'),
        })
    return Response({'ok': True, 'containers': containers, 'count': len(containers), 'error': None})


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
