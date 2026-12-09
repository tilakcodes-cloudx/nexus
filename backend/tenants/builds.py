"""Build-from-GitHub: run the proven kaniko -> skopeo build in the `builder`
namespace and report status/log/digest. Public github.com repos only (v1).

Nothing user-supplied reaches a shell: the repo URL and ref are validated
against strict patterns and passed as exec args / env vars. The image name is
server-generated (nexus-build-<schema>:<tag>), never taken from the user."""
import re
import secrets
from kubernetes import client, config
from .registry_auth import REGISTRY_PREFIX

BUILDER_NS = 'builder'
MAX_ACTIVE = 2
GIT_RE = re.compile(r'^https://github\.com/([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100})$')
REF_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$')
ID_RE = re.compile(r'^build-[0-9a-f]{8}$')
DIGEST_RE = re.compile(r'DIGEST (sha256:[0-9a-f]{64})')


class BuildError(RuntimeError):
    pass


def _clients():
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()
    return client.BatchV1Api(), client.CoreV1Api()


def validate(git_url, ref, subdomain):
    from .serializers import SUBDOMAIN_RE, RESERVED_SUBDOMAINS
    schema = (subdomain or '').lower().strip()
    if schema in RESERVED_SUBDOMAINS or not SUBDOMAIN_RE.match(schema):
        raise BuildError('subdomain is not valid or is reserved')
    url = (git_url or '').strip()
    if url.endswith('.git'):
        url = url[:-4]
    m = GIT_RE.match(url)
    if not m or '..' in url or m.group(1) in ('.', '..') or m.group(2) in ('.', '..'):
        raise BuildError('git_url must look like https://github.com/<owner>/<repo> (public repos only)')
    ref = (ref or '').strip()
    if ref and (not REF_RE.match(ref) or '..' in ref):
        raise BuildError('ref must be a branch or tag name')
    return url + '.git', ref, schema


def _body(job_id, schema, url, ref):
    tag = job_id.split('-', 1)[1]
    dest = '%s%s:%s' % (REGISTRY_PREFIX, schema, tag)
    clone = ['clone', '--depth', '1', '--single-branch']
    if ref:
        clone += ['--branch', ref]
    clone += ['--', url, '/src']
    labels = {'app': 'nexus-build', 'nexus-schema': schema}
    return {
        'apiVersion': 'batch/v1', 'kind': 'Job',
        'metadata': {'name': job_id, 'namespace': BUILDER_NS, 'labels': labels},
        'spec': {
            'backoffLimit': 0, 'activeDeadlineSeconds': 600, 'ttlSecondsAfterFinished': 3600,
            'template': {'metadata': {'labels': labels}, 'spec': {
                'restartPolicy': 'Never', 'automountServiceAccountToken': False,
                'nodeSelector': {'kubernetes.io/hostname': 'orca'},
                'securityContext': {'seccompProfile': {'type': 'RuntimeDefault'}},
                'volumes': [
                    {'name': 'src', 'emptyDir': {'sizeLimit': '1Gi'}},
                    {'name': 'out', 'emptyDir': {'sizeLimit': '2Gi'}},
                    {'name': 'pushcreds', 'secret': {'secretName': 'ghcr-push',
                        'items': [{'key': '.dockerconfigjson', 'path': 'config.json'}]}},
                ],
                'initContainers': [
                    {'name': 'clone', 'image': 'alpine/git:v2.45.2', 'command': ['git'], 'args': clone,
                     'env': [{'name': 'GIT_TERMINAL_PROMPT', 'value': '0'}],
                     'volumeMounts': [{'name': 'src', 'mountPath': '/src'}],
                     'resources': {'limits': {'cpu': '500m', 'memory': '256Mi'}}},
                    {'name': 'build', 'image': 'gcr.io/kaniko-project/executor:v1.23.2',
                     'args': ['--context=dir:///src', '--dockerfile=/src/Dockerfile', '--no-push',
                              '--tar-path=/out/image.tar', '--destination=nexus-build:local'],
                     'volumeMounts': [{'name': 'src', 'mountPath': '/src'}, {'name': 'out', 'mountPath': '/out'}],
                     'securityContext': {'appArmorProfile': {'type': 'Localhost',
                                                              'localhostProfile': 'nexus-kaniko'}},
                     'resources': {'limits': {'cpu': '2', 'memory': '2Gi'}}},
                ],
                'containers': [
                    {'name': 'push', 'image': 'quay.io/skopeo/stable:v1.16.1', 'command': ['sh', '-c'],
                     'args': ['skopeo copy --authfile /creds/config.json --digestfile /out/digest '
                              'docker-archive:/out/image.tar "docker://$DEST" && echo "DIGEST $(cat /out/digest)"'],
                     'env': [{'name': 'DEST', 'value': dest}],
                     'volumeMounts': [{'name': 'out', 'mountPath': '/out'},
                                      {'name': 'pushcreds', 'mountPath': '/creds', 'readOnly': True}],
                     'resources': {'limits': {'cpu': '500m', 'memory': '512Mi'}}},
                ],
            }},
        },
    }


def start_build(git_url, ref, subdomain):
    url, ref, schema = validate(git_url, ref, subdomain)
    batch, _ = _clients()
    jobs = batch.list_namespaced_job(BUILDER_NS, label_selector='app=nexus-build').items
    if sum(1 for j in jobs if (j.status.active or 0) > 0) >= MAX_ACTIVE:
        raise BuildError('too many builds are running right now; try again in a few minutes')
    job_id = 'build-' + secrets.token_hex(4)
    batch.create_namespaced_job(BUILDER_NS, _body(job_id, schema, url, ref))
    return {'id': job_id, 'schema': schema}


def _log(core, pod, container, tail):
    try:
        r = core.read_namespaced_pod_log(pod, BUILDER_NS, container=container,
                                         tail_lines=tail, _preload_content=False)
        return r.data.decode('utf-8', 'replace')
    except client.ApiException:
        return ''


def get_build(job_id):
    if not ID_RE.match(job_id or ''):
        raise BuildError('bad build id')
    batch, core = _clients()
    try:
        job = batch.read_namespaced_job(job_id, BUILDER_NS)
    except client.ApiException as e:
        if e.status == 404:
            raise BuildError('no such build (finished builds are kept for one hour)')
        raise
    if (job.metadata.labels or {}).get('app') != 'nexus-build':
        raise BuildError('no such build')
    schema = (job.metadata.labels or {}).get('nexus-schema', '')
    state = 'running'
    if job.status.succeeded:
        state = 'succeeded'
    elif job.status.failed:
        state = 'failed'
    pods = core.list_namespaced_pod(BUILDER_NS, label_selector='job-name=%s' % job_id).items
    log, digest = '', ''
    if pods:
        pn = pods[0].metadata.name
        parts = []
        for label, c, tail in (('clone', 'clone', 40), ('build', 'build', 80), ('push', 'push', 30)):
            t = _log(core, pn, c, tail)
            if t:
                parts.append('== %s ==\n%s' % (label, t.rstrip()))
            if c == 'push':
                m = DIGEST_RE.findall(t)
                digest = m[-1] if m else ''
        log = '\n'.join(parts)[-20000:]
    image = ''
    if state == 'succeeded':
        if digest and schema:
            image = '%s%s@%s' % (REGISTRY_PREFIX, schema, digest)
        else:
            state = 'failed'
    return {'id': job_id, 'state': state, 'log': log, 'image': image}
