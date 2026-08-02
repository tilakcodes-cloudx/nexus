import json
import time
import subprocess, shutil
KUBECTL_BIN = shutil.which('kubectl') or '/usr/local/bin/kubectl'
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


def _kubectl(args, timeout=15):
    try:
        return subprocess.run([KUBECTL_BIN] + args, capture_output=True, text=True, timeout=timeout)
    except Exception:
        return None


@api_view(['GET'])
@permission_classes([AllowAny])
def metrics(request):
    node_usage = {}
    top = _kubectl(['top', 'nodes', '--no-headers'])
    if top and top.returncode == 0:
        for line in top.stdout.strip().splitlines():
            parts = line.split()
            if len(parts) >= 5:
                node_usage[parts[0]] = {'cpu_pct': int(parts[2].rstrip('%') or 0),
                                        'mem_pct': int(parts[4].rstrip('%') or 0)}

    pod_usage = {}
    tp = _kubectl(['top', 'pods', '-A', '--no-headers'])
    if tp and tp.returncode == 0:
        for line in tp.stdout.strip().splitlines():
            parts = line.split()
            if len(parts) >= 4:
                pod_usage[parts[0] + '/' + parts[1]] = {'cpu': parts[2], 'mem': parts[3]}

    nodes = []
    gn = _kubectl(['get', 'nodes', '-o', 'json'])
    if gn and gn.returncode == 0:
        data = json.loads(gn.stdout)
        for item in data.get('items', []):
            name = item['metadata']['name']
            labels = item['metadata'].get('labels', {})
            roles = [k.split('/')[1] for k in labels if k.startswith('node-role.kubernetes.io/')]
            ready = any(c['type'] == 'Ready' and c['status'] == 'True'
                        for c in item['status'].get('conditions', []))
            u = node_usage.get(name, {'cpu_pct': 0, 'mem_pct': 0})
            nodes.append({'name': name, 'roles': ','.join(roles) or 'worker',
                          'ready': ready, 'cpu_pct': u['cpu_pct'], 'mem_pct': u['mem_pct'], 'pods': []})

    pods_running = 0
    tenants = {}
    gp = _kubectl(['get', 'pods', '-A', '-o', 'json'])
    if gp and gp.returncode == 0:
        pdata = json.loads(gp.stdout)
        by_node = {n['name']: n for n in nodes}
        for p in pdata.get('items', []):
            ns = p['metadata']['namespace']
            nm = p['metadata']['name']
            nodename = p['spec'].get('nodeName')
            phase = p['status'].get('phase', 'Unknown')
            if phase == 'Running':
                pods_running += 1
            usage = pod_usage.get(ns + '/' + nm, {'cpu': '-', 'mem': '-'})
            entry = {'name': nm, 'ns': ns, 'status': phase,
                     'node': nodename, 'cpu': usage['cpu'], 'mem': usage['mem']}
            if nodename in by_node:
                by_node[nodename]['pods'].append(entry)
            if ns.startswith('tenant-'):
                schema = ns[len('tenant-'):]
                tenants.setdefault(schema, {'schema': schema, 'namespace': ns, 'pods': []})
                tenants[schema]['pods'].append(entry)

    cpu_avg = round(sum(n['cpu_pct'] for n in nodes) / len(nodes)) if nodes else 0
    mem_avg = round(sum(n['mem_pct'] for n in nodes) / len(nodes)) if nodes else 0
    nodes_ready = sum(1 for n in nodes if n['ready'])

    return Response({'cpu_pct': cpu_avg, 'mem_pct': mem_avg, 'pods_running': pods_running,
                     'nodes_ready': nodes_ready, 'nodes': nodes,
                     'tenants': sorted(tenants.values(), key=lambda t: t['schema'])})


@api_view(['GET'])
@permission_classes([AllowAny])
def tenants_list(request):
    out = []
    r = _kubectl(['get', 'hpa', '-A', '--no-headers'])
    if r and r.returncode == 0:
        for line in r.stdout.strip().splitlines():
            parts = line.split()
            if len(parts) >= 7 and parts[0].startswith('tenant-'):
                out.append({'schema': parts[0][len('tenant-'):], 'namespace': parts[0],
                            'hpa': parts[1], 'targets': parts[3] if len(parts) > 3 else '-',
                            'replicas': parts[6] if len(parts) > 6 else '-'})
    return Response({'tenants': out})


@api_view(['POST'])
@permission_classes([AllowAny])
def kill_pod(request):
    ns = request.data.get('namespace')
    pod = request.data.get('pod')
    if not ns or not pod:
        return Response({'ok': False, 'error': 'namespace and pod required'}, status=400)
    if not ns.startswith('tenant-'):
        return Response({'ok': False, 'error': 'only tenant- namespaces allowed'}, status=403)
    r = _kubectl(['delete', 'pod', '-n', ns, pod, '--grace-period=0', '--ignore-not-found'])
    if r is None:
        return Response({'ok': False, 'error': 'kubectl unavailable'}, status=200)
    err = (r.stderr or '').lower()
    # already gone / mid-termination = fine, Kubernetes is already healing
    if r.returncode == 0 or 'not found' in err or 'notfound' in err:
        return Response({'ok': True, 'output': (r.stdout or '').strip() or 'pod already terminating'})
    # any other issue: report but DON'T 500 (keeps the UI smooth)
    return Response({'ok': False, 'error': r.stderr.strip()}, status=200)


@api_view(['POST'])
@permission_classes([AllowAny])
def scale(request):
    """Assign a fixed pod count to a tenant. Because an HPA controls the deployment,
    we raise the HPA floor (minReplicas) so the pods actually persist, and scale now for instant effect."""
    schema = request.data.get('schema')
    try:
        replicas = int(request.data.get('replicas'))
    except (TypeError, ValueError):
        return Response({'ok': False, 'error': 'replicas must be a number'}, status=400)
    if not schema:
        return Response({'ok': False, 'error': 'schema required'}, status=400)
    if replicas < 1 or replicas > 20:
        return Response({'ok': False, 'error': 'replicas must be 1-20'}, status=400)
    ns = f'tenant-{schema}'
    hpa = f'{schema}-hpa'
    dep = f'{schema}-app'
    patch = {'spec': {'minReplicas': replicas, 'maxReplicas': max(replicas, 10)}}
    try:
        r = subprocess.run([KUBECTL_BIN, 'patch', 'hpa', hpa, '-n', ns, '--type', 'merge', '-p', json.dumps(patch)],
                           capture_output=True, text=True, timeout=15)
    except Exception as e:
        return Response({'ok': False, 'error': str(e)}, status=200)
    err = (r.stderr or '').lower()
    if r.returncode == 0:
        # HPA floor raised; scale now for instant effect
        _kubectl(['scale', 'deployment', dep, '-n', ns, f'--replicas={replicas}'])
        return Response({'ok': True, 'replicas': replicas, 'mode': 'hpa-floor',
                         'output': (r.stdout or '').strip()})
    if 'not found' in err:
        # No HPA for this tenant -> fall back to a plain deployment scale (still real pods).
        sr = _kubectl(['scale', 'deployment', dep, '-n', ns, f'--replicas={replicas}'])
        if sr and sr.returncode == 0:
            return Response({'ok': True, 'replicas': replicas, 'mode': 'scale-only',
                             'note': 'no HPA on this tenant; scaled deployment directly',
                             'output': sr.stdout.strip()})
        return Response({'ok': False, 'error': (sr.stderr.strip() if sr else 'scale failed')}, status=200)
    return Response({'ok': False, 'error': r.stderr.strip()}, status=200)


@api_view(['POST'])
@permission_classes([AllowAny])
def reset_scale(request):
    """Return a tenant's HPA floor back to 2 (undo an assignment)."""
    schema = request.data.get('schema')
    if not schema:
        return Response({'ok': False, 'error': 'schema required'}, status=400)
    ns = f'tenant-{schema}'
    hpa = f'{schema}-hpa'
    patch = {'spec': {'minReplicas': 2, 'maxReplicas': 10}}
    r = subprocess.run([KUBECTL_BIN, 'patch', 'hpa', hpa, '-n', ns, '--type', 'merge', '-p', json.dumps(patch)],
                       capture_output=True, text=True, timeout=15)
    return Response({'ok': r.returncode == 0})


@api_view(['POST'])
@permission_classes([AllowAny])
def surge(request):
    """Launch a REAL load-generator Job against a tenant's Service.
    Real traffic -> real CPU -> real HPA scale-up."""
    schema = request.data.get('schema')
    if not schema:
        return Response({'ok': False, 'error': 'schema required'}, status=400)
    ns = f'tenant-{schema}'
    svc = f'{schema}-svc'
    job_name = f'surge-{schema}'
    duration = int(request.data.get('duration', 70))

    _kubectl(['delete', 'job', job_name, '-n', ns, '--ignore-not-found'])

    manifest = {
        "apiVersion": "batch/v1", "kind": "Job",
        "metadata": {"name": job_name, "namespace": ns},
        "spec": {
            "backoffLimit": 0, "parallelism": 10, "ttlSecondsAfterFinished": 30,
            "template": {"spec": {"restartPolicy": "Never", "containers": [{
                "name": "load", "image": "busybox:1.36",
                # Every tenant namespace now carries a ResourceQuota (Phase 6
                # isolation). A quota that sets requests.* rejects any pod that
                # declares none — and it rejects the POD, not the Job, so the
                # apply below would still succeed and this endpoint would report
                # a surge that never generated a single request. Sized so all
                # `parallelism` pods fit alongside the tenant's app pods.
                "resources": {
                    "requests": {"cpu": "10m", "memory": "16Mi"},
                    "limits": {"cpu": "100m", "memory": "32Mi"},
                },
                "command": ["/bin/sh", "-c",
                            f"end=$(( $(date +%s) + {duration} )); "
                            f"while [ $(date +%s) -lt $end ]; do "
                            f"wget -q -O /dev/null http://{svc}.{ns}.svc.cluster.local/ 2>/dev/null; done"]
            }]}}
        }
    }
    r = subprocess.run([KUBECTL_BIN, 'apply', '-f', '-'],
                       input=json.dumps(manifest), capture_output=True, text=True, timeout=15)
    if r.returncode != 0:
        return Response({'ok': False, 'error': r.stderr.strip()}, status=500)

    # A created Job is not a running load generator. The scheduler, and the
    # namespace ResourceQuota, get their say afterwards — and they reject the
    # POD, leaving a perfectly healthy Job with zero pods behind it. Confirm at
    # least one pod actually came up before reporting success.
    active, reason = 0, ''
    for _ in range(6):
        time.sleep(0.5)
        got = _kubectl(['get', 'job', job_name, '-n', ns, '-o', 'json'], timeout=10)
        if not got or got.returncode != 0:
            continue
        status = json.loads(got.stdout).get('status', {})
        active = status.get('active', 0) or 0
        if active:
            break
        for cond in status.get('conditions', []):
            if cond.get('type') == 'Failed':
                reason = cond.get('message', '') or cond.get('reason', '')

    if not active:
        ev = _kubectl(['get', 'events', '-n', ns, '--field-selector',
                       f'involvedObject.name={job_name},reason=FailedCreate',
                       '-o', 'jsonpath={.items[-1:].message}'], timeout=10)
        if ev and ev.returncode == 0 and ev.stdout.strip():
            reason = ev.stdout.strip()
        return Response({'ok': False, 'job': job_name, 'namespace': ns,
                         'error': reason or 'Job created but no load pods started.'},
                        status=500)

    return Response({'ok': True, 'job': job_name, 'namespace': ns, 'pods': active,
                     'message': f'Load generator launched against {svc} for {duration}s.'})


@api_view(['GET'])
@permission_classes([AllowAny])
def nodes(request):
    """Real cluster nodes with status, capacity, cordon state, and their pods."""
    node_usage = {}
    top = _kubectl(['top', 'nodes', '--no-headers'])
    if top and top.returncode == 0:
        for line in top.stdout.strip().splitlines():
            parts = line.split()
            if len(parts) >= 5:
                node_usage[parts[0]] = {'cpu_pct': int(parts[2].rstrip('%') or 0),
                                        'mem_pct': int(parts[4].rstrip('%') or 0)}

    out = []
    gn = _kubectl(['get', 'nodes', '-o', 'json'])
    if gn and gn.returncode == 0:
        data = json.loads(gn.stdout)
        for item in data.get('items', []):
            name = item['metadata']['name']
            labels = item['metadata'].get('labels', {})
            roles = [k.split('/')[1] for k in labels if k.startswith('node-role.kubernetes.io/')]
            ready = any(c['type'] == 'Ready' and c['status'] == 'True'
                        for c in item['status'].get('conditions', []))
            unschedulable = bool(item['spec'].get('unschedulable', False))
            cap = item['status'].get('capacity', {})
            ninfo = item['status'].get('nodeInfo', {})
            u = node_usage.get(name, {'cpu_pct': 0, 'mem_pct': 0})
            out.append({
                'name': name,
                'roles': ','.join(roles) or 'worker',
                'ready': ready,
                'cordoned': unschedulable,
                'cpu_pct': u['cpu_pct'], 'mem_pct': u['mem_pct'],
                'cores': cap.get('cpu', '?'),
                'memory': cap.get('memory', '?'),
                'kubelet': ninfo.get('kubeletVersion', ''),
                'os': ninfo.get('osImage', ''),
                'pods': [],
            })

    gp = _kubectl(['get', 'pods', '-A', '-o', 'json'])
    if gp and gp.returncode == 0:
        by = {n['name']: n for n in out}
        pdata = json.loads(gp.stdout)
        for p in pdata.get('items', []):
            nn = p['spec'].get('nodeName')
            if nn in by:
                by[nn]['pods'].append({
                    'name': p['metadata']['name'],
                    'ns': p['metadata']['namespace'],
                    'status': p['status'].get('phase', 'Unknown'),
                })

    return Response({'nodes': out, 'node_count': len(out)})


@api_view(['POST'])
@permission_classes([AllowAny])
def cordon(request):
    """Cordon or uncordon a real node (mark (un)schedulable)."""
    node = request.data.get('node')
    action = request.data.get('action', 'cordon')  # 'cordon' | 'uncordon'
    if not node:
        return Response({'ok': False, 'error': 'node required'}, status=200)
    verb = 'uncordon' if action == 'uncordon' else 'cordon'
    r = _kubectl([verb, node])
    if r and r.returncode == 0:
        return Response({'ok': True, 'action': verb, 'output': r.stdout.strip()})
    return Response({'ok': False, 'error': (r.stderr.strip() if r else 'failed')}, status=200)


@api_view(['POST'])
@permission_classes([AllowAny])
def drain(request):
    """Really drain a node (evict pods). Runs in background; watch nodes poll for live eviction."""
    node = request.data.get('node')
    if not node:
        return Response({'ok': False, 'error': 'node required'}, status=200)
    try:
        subprocess.Popen(['kubectl', 'drain', node, '--ignore-daemonsets',
                          '--delete-emptydir-data', '--force', '--grace-period=10', '--timeout=90s'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return Response({'ok': True, 'message': f'draining {node} — watch pods evict live'})
    except Exception as e:
        return Response({'ok': False, 'error': str(e)}, status=200)
