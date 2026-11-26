"""
B3 — scan a tenant-supplied container image BEFORE anything is deployed.

WHY THIS RUNS HERE AND NOT AT ADMISSION
---------------------------------------
The obvious place for an image gate is a Kyverno hook at admission time. It was
weighed and it cannot be built, for three reasons measured on this node:

  1. KYVERNO HAS NO SCANNER. Its v1 rule types are validate / mutate / generate
     / verifyImages / context / imageExtractors. `verifyImages` verifies Cosign
     and Notary SIGNATURES AND ATTESTATIONS — it does not scan. Gating on
     vulnerabilities there needs a pre-existing signed attestation of a scan,
     which an arbitrary tenant-supplied public image will never carry.
  2. THE TIME BUDGET IS OFF BY AN ORDER OF MAGNITUDE. Measured 2026-08-19:
     60.5s cold (1.3 GB DB download), 12.6s warm-DB/new-image, 4.1-4.7s fully
     warm. The Kyverno webhook timeout is 10s and Kubernetes caps it at 30s.
  3. ADMISSION FIRES FAR MORE OFTEN THAN DEPLOYS. Every HPA scale-up, ReplicaSet
     replacement, eviction and reboot re-admits pods. A scan on that path means
     the pod that must come back at 3am cannot, because the scan is cold — on a
     laptop that is power-keyed off daily.

So the split is: EXPENSIVE CHECK AT THE DOOR, where a human is waiting and a 400
is a useful answer; CHEAP INVARIANT AT ADMISSION, where neither is true. This
module is the door. The invariant is `require-digest-pinned-image` in
nexus-ops/kyverno-tenant-baseline.yaml, which costs a string comparison and
guarantees that what RUNS is what was SCANNED.

That pairing is the whole design. A scan alone is a door check that a mutable
tag walks straight through: `:latest` scanned is not `:latest` later pulled.
Trivy hands back the digest it actually read (Metadata.RepoDigests), so one
operation yields both the verdict and the pin, and the TOCTOU closes.

WHAT BLOCKS, AND WHY IT IS NOT THE CI SPLIT
-------------------------------------------
    GATE   (400)  CRITICAL with a FixedVersion
    REPORT (200)  HIGH, and CRITICAL with no fix available

CI has TWO Trivy gates and they differ on purpose: `scan-type: config` is
CRITICAL,HIGH + exit-code 1 (blocking), `scan-type: image` is CRITICAL +
exit-code 0 (report-only, "base image is upstream-controlled"). NEITHER
transfers here unchanged, and this is deliberate rather than an oversight:

  * report-only does not transfer, because the rationale was that nobody here
    chose the base image. A tenant DID choose this one and we can refuse it.
  * CRITICAL+HIGH blocking does not transfer, because measured against real
    images it refuses everything: python:3.9-slim scores 7 CRITICAL / 47 HIGH
    and node:18-slim 8 / 46. A gate that refuses every ordinary base image gets
    switched off within a week, and a switched-off gate protects nothing.

Blocking only on FIXABLE criticals means a tenant is never refused for a CVE it
cannot act on — of python:3.9-slim's 7 criticals only 3 have a fix. The refusal
always comes with something to do about it.

The platform default (nginxinc/nginx-unprivileged:alpine) scores 0/0, so the
default path never trips this gate and leaving `image` blank is always a working
escape hatch.

IT FAILS CLOSED. Docker missing, no network, stale vulnerability DB, unparseable
output, timeout — every one of them refuses the create with the real error. There
is no branch in this module that returns a permissive default, because "the
scanner was unavailable so we admitted it" is exactly the green-over-nothing this
project keeps being bitten by (hard rule #2).
"""

import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone

# The scanner. Pinned to the same image CI uses so a local reproduction and the
# pipeline cannot disagree about what "Trivy says" means.
TRIVY_IMAGE = 'aquasec/trivy:latest'
DOCKER_BIN = '/usr/bin/docker'

# Persistent across runs and across reboots — NOT /tmp, which is tmpfs on this
# node. A wiped cache turns every scan back into the 60s cold path.
TRIVY_CACHE_DIR = '/home/orcab/.cache/nexus-trivy'

# Wall-clock ceiling for one scan. Generous against the measured 4-13s warm path
# because a first-time image still has to be pulled, but bounded: an unbounded
# subprocess in a request handler is a hung tenant creation.
SCAN_TIMEOUT_SECONDS = 180

# What we ask Trivy for. HIGH is fetched even though it does not block, because
# it is reported and stored — a gate that discards the evidence it did not act
# on cannot explain itself later.
SCAN_SEVERITIES = 'CRITICAL,HIGH'

# Only these block. Kept as a named constant rather than inlined so the mutation
# test can flip it and the suite is required to notice.
BLOCKING_SEVERITIES = frozenset({'CRITICAL'})
BLOCK_ONLY_IF_FIXABLE = True

# Same shape check the serializer applies. Duplicated deliberately: this module
# must not trust its caller. Importing from serializers would also make a
# request-path module depend on DRF, which the systemd timer path does not want.
_IMAGE_RE = re.compile(
    r'^'
    r'(?:(?P<registry>[a-z0-9]([a-z0-9.\-]*[a-z0-9])?(?::\d{1,5})?)/)?'
    r'(?P<name>[a-z0-9]+(?:[._\-/][a-z0-9]+)*)'
    r'(?::(?P<tag>[\w][\w.\-]{0,127}))?'
    r'(?:@(?P<digest>[a-z0-9]+(?:[.+_-][a-z0-9]+)*:[a-fA-F0-9]{32,}))?'
    r'$'
)

_SHELL_METACHARACTERS = set(';|&$`<>()[]{}!*?\\"\'\n\r\t')


class ImageScanError(RuntimeError):
    """The scan could not be completed, so the answer is UNKNOWN.

    Never raised to mean "the image is bad" — that is a clean verdict with
    `blocked=True`. This means we do not know, and an unknown must not be
    rounded to admitted.
    """


class ImageBlocked(RuntimeError):
    """The scan completed and the image is refused. Carries the verdict."""

    def __init__(self, verdict):
        self.verdict = verdict
        super().__init__(verdict['summary'])


def _guard_reference(image):
    """Validate an image reference before it reaches an argv.

    Raises ImageScanError; never normalises bad input into something plausible.
    A wrong-but-well-formed reference points at a real image somewhere, and the
    failure would surface as a running container nobody chose.
    """
    if not isinstance(image, str):
        raise ImageScanError('image reference must be a string, got %r' % type(image).__name__)
    image = image.strip()
    if not image:
        raise ImageScanError('image reference is empty')
    if len(image) > 512:
        raise ImageScanError('image reference is %d characters; the maximum is 512' % len(image))
    # A leading dash is the dangerous one and the regex below would also reject
    # it, but it gets its own check because the consequence is specific: argv is
    # positional, so `-o` as an "image" becomes a Trivy FLAG rather than a
    # rejected name. shell=False does not help with that — there is no shell
    # involved, the argument is simply parsed by the program we invoked.
    if image.startswith('-'):
        raise ImageScanError(
            'image reference may not start with "-" (it would be read as a flag): %r' % image)
    if any(c.isspace() for c in image):
        raise ImageScanError('image reference contains whitespace: %r' % image)
    bad = set(image) & _SHELL_METACHARACTERS
    if bad:
        raise ImageScanError(
            'image reference contains illegal character(s): %s' % ' '.join(sorted(bad)))
    if not _IMAGE_RE.match(image):
        raise ImageScanError('not a well-formed image reference: %r' % image)
    return image


def db_metadata_path(cache_dir=None):
    return os.path.join(cache_dir or TRIVY_CACHE_DIR, 'db', 'metadata.json')


def assert_db_fresh(cache_dir=None, now=None):
    """Refuse to scan against a stale vulnerability database.

    THIS IS THE CHECK THAT KEEPS THE GATE HONEST OVER TIME. The create path runs
    with --skip-db-update so it costs 4-13s instead of 60s, which means nothing
    in that path refreshes the DB. Without this assertion the gate would keep
    returning PASS as the database aged out from under it, reporting green over
    a scanner that had stopped knowing about new CVEs. Same failure as the drift
    detector's stale cache, and it is handled the same way: staleness is a
    first-class finding, not a warning.

    Trivy stamps its own freshness contract into db/metadata.json as NextUpdate,
    so this uses the scanner's own definition of current rather than inventing a
    threshold.

    The cache is written by root (docker runs as root by default) but db/ is
    0755 and metadata.json 0644, so an unprivileged reader can check freshness
    without owning the cache. Verified 2026-08-19.
    """
    path = db_metadata_path(cache_dir)
    now = now or datetime.now(timezone.utc)
    if not os.path.exists(path):
        raise ImageScanError(
            'Trivy vulnerability DB is not present at %s. The scan gate cannot '
            'run without it. Populate it with: nexus-ops/trivy-db-refresh.sh '
            '(or install nexus-trivy-db-refresh.timer).' % path)
    try:
        with open(path) as fh:
            meta = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ImageScanError('Trivy DB metadata at %s is unreadable: %s' % (path, exc))

    raw = meta.get('NextUpdate')
    if not raw:
        raise ImageScanError('Trivy DB metadata has no NextUpdate field; cannot judge freshness')
    try:
        # Trivy writes RFC3339 with nanoseconds, which fromisoformat rejects on
        # older Pythons. Truncate to microseconds rather than reaching for a
        # dependency.
        cleaned = re.sub(r'(\.\d{6})\d+', r'\1', raw.replace('Z', '+00:00'))
        next_update = datetime.fromisoformat(cleaned)
    except ValueError as exc:
        raise ImageScanError('Trivy DB NextUpdate %r is unparseable: %s' % (raw, exc))

    if now > next_update:
        age_h = (now - next_update).total_seconds() / 3600.0
        raise ImageScanError(
            'Trivy vulnerability DB is STALE — it expired %.1f hours ago '
            '(NextUpdate %s). Refusing to scan against it, because a stale DB '
            'returns PASS for CVEs it has never heard of. Refresh with '
            'nexus-ops/trivy-db-refresh.sh.' % (age_h, raw))
    return next_update


def classify(report, blocking_severities=None, block_only_if_fixable=None):
    """Turn a Trivy JSON report into a verdict. Pure — no I/O, no subprocess.

    Split out from the subprocess plumbing so the interesting decision can be
    tested against recorded reports without docker, a network or a cluster.
    """
    blocking = BLOCKING_SEVERITIES if blocking_severities is None else blocking_severities
    only_fixable = BLOCK_ONLY_IF_FIXABLE if block_only_if_fixable is None else block_only_if_fixable

    if not isinstance(report, dict):
        raise ImageScanError('Trivy report is not an object: %r' % type(report).__name__)

    counts, fixable_counts, blocking_findings = {}, {}, []
    for result in report.get('Results') or []:
        for vuln in result.get('Vulnerabilities') or []:
            sev = vuln.get('Severity') or 'UNKNOWN'
            fixed = vuln.get('FixedVersion') or ''
            counts[sev] = counts.get(sev, 0) + 1
            if fixed:
                fixable_counts[sev] = fixable_counts.get(sev, 0) + 1
            if sev in blocking and (fixed or not only_fixable):
                blocking_findings.append({
                    'id': vuln.get('VulnerabilityID') or '?',
                    'pkg': vuln.get('PkgName') or '?',
                    'installed': vuln.get('InstalledVersion') or '?',
                    'fixed': fixed or '(no fix available)',
                    'severity': sev,
                })

    # RepoDigests is how the tag gets pinned to what was actually scanned. Its
    # absence is not cosmetic — without it we would deploy a floating tag whose
    # content can differ from the bytes this verdict describes — so it is an
    # error rather than a silently empty field.
    digests = (report.get('Metadata') or {}).get('RepoDigests') or []
    resolved = digests[0] if digests else ''

    blocking_findings.sort(key=lambda f: (f['severity'], f['id']))
    verdict = {
        'blocked': bool(blocking_findings),
        'counts': counts,
        'fixable_counts': fixable_counts,
        'blocking': blocking_findings,
        'resolved': resolved,
        'artifact': report.get('ArtifactName') or '',
        'scanned_at': datetime.now(timezone.utc).isoformat(),
        'policy': {
            'blocking_severities': sorted(blocking),
            'block_only_if_fixable': only_fixable,
        },
    }
    verdict['summary'] = _summarise(verdict)
    return verdict


def _counts_line(verdict):
    """Just the findings, with no verdict word in front."""
    c, f = verdict['counts'], verdict['fixable_counts']
    parts = [
        '%s %d (%d fixable)' % (sev, c.get(sev, 0), f.get(sev, 0))
        for sev in ('CRITICAL', 'HIGH') if c.get(sev)
    ]
    return ', '.join(parts) if parts else 'no CRITICAL or HIGH findings'


def _summarise(verdict):
    # Verdict + counts, for the stored summary and the logs. Kept SEPARATE from
    # _counts_line because format_rejection() renders the counts underneath a
    # "Reported but NOT blocking" heading, where a leading "BLOCKED:" would flatly
    # contradict the sentence it sits in.
    return '%s: %s' % ('BLOCKED' if verdict['blocked'] else 'passed',
                       _counts_line(verdict))


def format_rejection(image, verdict, limit=10):
    """The 400 body. Names the CVEs and their fixed versions.

    A refusal that just says "image failed scanning" makes the tenant guess. The
    fixed version is the actionable half and it is why only fixable criticals
    block at all.
    """
    lines = [
        'Image %r was refused by the NEXUS image scan gate.' % image,
        '',
        '%d blocking finding(s) — CRITICAL severity with a fix available:'
        % len(verdict['blocking']),
    ]
    for f in verdict['blocking'][:limit]:
        lines.append('  %s  %s %s -> fixed in %s'
                     % (f['id'], f['pkg'], f['installed'], f['fixed']))
    if len(verdict['blocking']) > limit:
        lines.append('  ... and %d more' % (len(verdict['blocking']) - limit))
    lines += [
        '',
        'Full scan result: %s.' % _counts_line(verdict),
        'HIGH findings and criticals with no available fix do not block — you '
        'are not refused for a CVE you cannot act on.',
        '',
        'Fix by rebuilding on a patched base image, or omit "image" to use the '
        'platform default (a pinned nginx image; its known findings are reported, not gated).',
    ]
    return '\n'.join(lines)


SCANNER_NAMESPACE = 'scanner'
SCANNER_TRIVY_IMAGE = 'aquasec/trivy:0.76.2'
SCANNER_CACHE_PVC = 'trivy-cache'


def _job_spec(name, image):
    """Trivy Job; for NEXUS-built (private) images it also mounts the read-only pull credential."""
    from kubernetes import client
    from .registry_auth import is_private_ref, PULL_SECRET_NAME
    job = _job_spec_base(name, image)
    if is_private_ref(image):
        pod = job.spec.template.spec
        pod.volumes.append(client.V1Volume(
            name='dockercfg',
            secret=client.V1SecretVolumeSource(
                secret_name=PULL_SECRET_NAME,
                items=[client.V1KeyToPath(key='.dockerconfigjson', path='config.json')])))
        c = pod.containers[0]
        c.volume_mounts.append(client.V1VolumeMount(name='dockercfg', mount_path='/dockercfg', read_only=True))
        c.env.append(client.V1EnvVar(name='DOCKER_CONFIG', value='/dockercfg'))
    return job


def _job_spec_base(name, image):
    from kubernetes import client
    return client.V1Job(
        metadata=client.V1ObjectMeta(name=name, namespace=SCANNER_NAMESPACE),
        spec=client.V1JobSpec(
            backoff_limit=0, ttl_seconds_after_finished=300, active_deadline_seconds=SCAN_TIMEOUT_SECONDS,
            template=client.V1PodTemplateSpec(spec=client.V1PodSpec(
                restart_policy='Never', automount_service_account_token=False,
                security_context=client.V1PodSecurityContext(
                    run_as_user=1000, run_as_group=1000, fs_group=1000, run_as_non_root=True),
                containers=[client.V1Container(
                    name='trivy', image=SCANNER_TRIVY_IMAGE,
                    # No --skip-db-update: Trivy refreshes the DB itself when past NextUpdate,
                    # so a stale database cannot silently pass.
                    args=['image', '--quiet', '--format', 'json', '--severity', SCAN_SEVERITIES, '--', image],
                    env=[client.V1EnvVar(name='TRIVY_CACHE_DIR', value='/cache'), client.V1EnvVar(name='HOME', value='/tmp')],
                    resources=client.V1ResourceRequirements(requests={'cpu': '100m', 'memory': '256Mi'}, limits={'cpu': '1', 'memory': '1Gi'}),
                    volume_mounts=[client.V1VolumeMount(name='cache', mount_path='/cache')],
                )],
                volumes=[client.V1Volume(name='cache', persistent_volume_claim=client.V1PersistentVolumeClaimVolumeSource(claim_name=SCANNER_CACHE_PVC))],
            )),
        ),
    )


def _pod_log(core, pod_name):
    # _preload_content=False returns the raw body; the default path can hand back a repr of bytes.
    raw = core.read_namespaced_pod_log(pod_name, SCANNER_NAMESPACE, _preload_content=False).data
    return raw.decode('utf-8', 'replace') if isinstance(raw, (bytes, bytearray)) else str(raw)


def scan_image(image, cache_dir=None, timeout=None, now=None):
    """Scan one image by running Trivy as a Job in the scanner namespace.

    Returns a verdict dict (the scan RAN; verdict['blocked'] is the answer).
    Raises ImageScanError for everything else, so an unknown is never admitted.
    cache_dir and now are accepted for signature compatibility and ignored.
    """
    import time, uuid
    from kubernetes import client
    from kubernetes.client.rest import ApiException
    from .k8s_provisioner import get_k8s_clients
    image = _guard_reference(image)
    limit = timeout or SCAN_TIMEOUT_SECONDS
    try:
        get_k8s_clients()
        batch, core = client.BatchV1Api(), client.CoreV1Api()
    except Exception as exc:
        raise ImageScanError('could not reach the Kubernetes API to run the scan: %s' % exc)

    name = 'scan-' + uuid.uuid4().hex[:10]
    from .registry_auth import is_private_ref, ensure_pull_secret
    if is_private_ref(image):
        try:
            ensure_pull_secret(core, SCANNER_NAMESPACE)
        except Exception as exc:
            raise ImageScanError('could not provide registry credentials for the scan: %s' % exc)
    try:
        batch.create_namespaced_job(SCANNER_NAMESPACE, _job_spec(name, image))
    except Exception as exc:
        raise ImageScanError('could not start the scan Job: %s' % exc)
    try:
        deadline = time.monotonic() + limit
        phase = None
        while time.monotonic() < deadline:
            pods = core.list_namespaced_pod(SCANNER_NAMESPACE, label_selector='job-name=' + name).items
            phase = pods[0].status.phase if pods else None
            if phase in ('Succeeded', 'Failed'):
                break
            time.sleep(2)
        if phase != 'Succeeded':
            detail = ''
            if phase == 'Failed':
                try:
                    detail = _pod_log(core, pods[0].metadata.name)[-1500:]
                except Exception:
                    pass
            raise ImageScanError('image scan of %r did not complete (%s). Refusing rather than admitting an unscanned image. %s'
                                 % (image, phase or 'no pod', detail.strip()))
        try:
            out = _pod_log(core, pods[0].metadata.name)
            report = json.loads(out)
        except ValueError as exc:
            raise ImageScanError('image scan of %r returned unparseable output: %s' % (image, exc))
        except ApiException as exc:
            raise ImageScanError('could not read the scan result: %s' % exc)
        verdict = classify(report)
        if not verdict['resolved']:
            raise ImageScanError('image scan of %r produced no RepoDigest, so the image cannot be pinned to what was scanned. Refusing.' % image)
        return verdict
    finally:
        try:
            batch.delete_namespaced_job(name, SCANNER_NAMESPACE, propagation_policy='Background')
        except Exception:
            pass


def _scan_image_docker(image, cache_dir=None, timeout=None, now=None):
    """Scan one image and return a verdict dict. Raises ImageScanError if UNKNOWN.

    Returning a verdict means the scan RAN. `verdict['blocked']` is the answer.
    """
    image = _guard_reference(image)
    cache_dir = cache_dir or TRIVY_CACHE_DIR

    if not os.path.exists(DOCKER_BIN) and not shutil.which('docker'):
        raise ImageScanError(
            'docker is not available at %s, so the image scan gate cannot run. '
            'Refusing rather than admitting an unscanned image.' % DOCKER_BIN)

    assert_db_fresh(cache_dir, now=now)

    # argv is a LIST and shell=False, so ';' and '&&' are inert data rather than
    # metacharacters. `--` ends option parsing so the reference cannot be read
    # as a flag even if the leading-dash guard above is ever weakened.
    argv = [
        DOCKER_BIN, 'run', '--rm',
        '--network', 'host',
        '-v', '%s:/root/.cache/trivy' % cache_dir,
        TRIVY_IMAGE, 'image',
        '--quiet',
        '--skip-db-update',
        '--format', 'json',
        '--severity', SCAN_SEVERITIES,
        '--', image,
    ]
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout or SCAN_TIMEOUT_SECONDS,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        raise ImageScanError(
            'image scan of %r timed out after %ds. Refusing rather than '
            'admitting an unscanned image.' % (image, timeout or SCAN_TIMEOUT_SECONDS))
    except OSError as exc:
        raise ImageScanError('could not run the image scanner: %s' % exc)

    if proc.returncode != 0:
        # Trivy exits non-zero for an unreachable registry, an image that does
        # not exist, a malformed reference it accepted but could not resolve,
        # and its own internal errors. All of them are UNKNOWN, none of them are
        # "clean". The real stderr goes back so the tenant sees why.
        err = (proc.stderr or proc.stdout or '').strip()
        raise ImageScanError(
            'image scan of %r failed (exit %d): %s'
            % (image, proc.returncode, err[:2000] or '<no output>'))

    try:
        report = json.loads(proc.stdout)
    except ValueError as exc:
        raise ImageScanError(
            'image scan of %r returned unparseable output: %s' % (image, exc))

    verdict = classify(report)
    if not verdict['resolved']:
        raise ImageScanError(
            'image scan of %r produced no RepoDigest, so the image cannot be '
            'pinned to what was scanned. Refusing: without a digest the tag '
            'could resolve to different bytes at pull time.' % image)
    return verdict


def scan_or_raise(image):
    """Convenience for the request path: scan, and raise ImageBlocked if refused."""
    verdict = scan_image(image)
    if verdict['blocked']:
        raise ImageBlocked(verdict)
    return verdict
