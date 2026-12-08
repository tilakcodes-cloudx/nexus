import os
import subprocess
import sys
from pathlib import Path

from kubernetes import client, config
from kubernetes.client.rest import ApiException


# ---------------------------------------------------------------------------
# Platform tenant sizing — SINGLE SOURCE OF TRUTH.
#
# These feed three things that MUST agree: the container's resources block, the
# HPA ceiling, and the ResourceQuota. A quota that does not admit what the pods
# declare does not fail loudly — Kubernetes creates the Deployment fine and just
# refuses the pods, so the UI reports success over a tenant that never starts.
# Deriving all three from here is what stops that drift.
#
# The multipliers reproduce terraform/main.tf section 9 exactly, so a tenant's
# ceiling does not depend on which path provisioned it.
# ---------------------------------------------------------------------------
TENANT_MIN_REPLICAS = 2
TENANT_MAX_REPLICAS = 10

POD_CPU_REQUEST_M = 50    # m   per pod  -> quota requests.cpu    = max * 50m
POD_MEM_REQUEST_MI = 64   # Mi  per pod  -> quota requests.memory = max * 64Mi
POD_CPU_LIMIT_M = 200     # m   per pod  -> quota limits.cpu      = max * 200m

# Mirrors section 9's `max_replicas * 256Mi`. Since 2026-08-04 this is no longer
# 2x the container's limit — POD_MEM_LIMIT_MI was raised from 128Mi to 256Mi to
# match the hardened spec Terraform ran for ssmrv, so the two are now EQUAL.
#
# The consequence, stated rather than discovered later: at HPA max the quota's
# limits.memory is consumed EXACTLY, with zero headroom (10 x 256Mi = 2560Mi).
# That is the same shape already documented for demo2's requests.cpu and
# requests.memory, and it is what ssmrv has run with all along. The `pods`
# ceiling (max + 5) still binds first in practice.
QUOTA_MEM_LIMIT_PER_POD_MI = 256
POD_MEM_LIMIT_MI = 256

# ---------------------------------------------------------------------------
# Tenant workload image and port — the hardened spec, matching terraform/main.tf
# section 4 exactly (2026-08-04, SSMRV-WORKLOAD-HANDOFF step 1).
#
# DIGEST-PINNED ON PURPOSE. `:alpine` is a floating tag — the image behind it
# changes without warning, so two deploys months apart produce different
# infrastructure from identical code. The digest is also what Checkov's
# CKV_K8S_14 / CKV_K8S_43 require, and once the workload leaves Terraform this
# constant is the ONLY thing keeping those checks satisfiable.
#
# To roll forward: docker pull, then read the new digest from
#   kubectl get pod -n tenant-<t> -o jsonpath='{..imageID}'
TENANT_IMAGE = (
    "nginxinc/nginx-unprivileged:alpine"
    "@sha256:a718212f9cf21e241f14067333000a3f0930292f5354fe0db269e9a2a2596b9e"
)

# 8080, not 80. nginx-unprivileged runs unprivileged and CANNOT bind a privileged
# port — this is the whole reason the image is safe to run non-root, and the
# reason plain `nginx:alpine` CrashLoopBackOffs under this pod securityContext.
TENANT_CONTAINER_PORT = 8080

# ---------------------------------------------------------------------------
# The uid every tenant container runs as. ABOVE 10000 ON PURPOSE (Checkov
# CKV_K8S_40): uids below that range collide with accounts a host distribution
# hands out, so a container escaping its namespace lands on an identity the host
# already trusts. 10101 keeps the image's own "101" lineage legible.
#
# This is NOT the image's baked-in uid — the image ships 101. nginx-unprivileged
# tolerates an arbitrary uid, which was verified by RUNNING it, not assumed:
# uid 10101 + sealed rootfs + cap-drop ALL + no-new-privileges serves 200.
#
# fsGroup MUST equal this value, and that coupling is load-bearing rather than
# tidy. The tmpfs volumes below are the only writable paths, and Kubernetes
# group-owns an emptyDir to fsGroup. Raising run_as_user while leaving fs_group
# at 101 makes /tmp unwritable, and nginx dies at startup with
#   [emerg] mkdir() "/tmp/proxy_temp" failed (13: Permission denied)
# — the exact CrashLoopBackOff signature of the 2026-07-30 nginx:alpine wedge.
# Proven by a deliberate control run that reproduced that error. Change the two
# together or not at all.
TENANT_RUN_AS_UID = 10101

# Spare pod slots for rolling updates and one-off Jobs (e.g. the surge load
# generator) on top of a fully scaled-out tenant.
QUOTA_POD_SLACK = 5


def tenant_base_domain():
    """Domain tenants are served under (NEXUS_BASE_DOMAIN). No default on purpose:
    a silent fallback to another deployment's domain is how hostnames go wrong."""
    d = os.environ.get("NEXUS_BASE_DOMAIN", "").strip().strip(".")
    if not d:
        raise RuntimeError("NEXUS_BASE_DOMAIN is not set")
    return d


def tenant_host(schema_name):
    return f"{schema_name}.{tenant_base_domain()}"


def get_k8s_clients():
    """Load kubeconfig and return API clients we need."""
    try:
        config.load_incluster_config()   # inside a pod: the ServiceAccount token
    except config.ConfigException:
        config.load_kube_config()        # on a workstation: ~/.kube/config
    return client.CoreV1Api(), client.AppsV1Api(), client.AutoscalingV2Api(), client.NetworkingV1Api(), client.CustomObjectsApi()


def build_tenant_isolation_labels(schema_name: str):
    """
    Provenance labels shared by BOTH isolation objects — distinct from
    Terraform's (managed-by=terraform / provisioned-by=gitops) so
    `kubectl get netpol -A --show-labels` tells you which path owns any given
    object.

    Defined once because two copies of a label set is exactly the drift this
    module keeps designing against: the quota and the netpol must agree about
    who provisioned them, or the ownership signal above stops being reliable.
    """
    return {
        "app.kubernetes.io/part-of": "nexus",
        "app.kubernetes.io/managed-by": "nexus-provisioner",
        "nexus.io/provisioned-by": "django",
        "nexus.io/tenant": schema_name,
    }


def build_tenant_resource_quota(namespace_name: str, schema_name: str):
    """
    Build the tenant ResourceQuota. PURE — constructs and returns the object,
    talks to nothing. Extracted from ensure_tenant_isolation() on 2026-08-04 so
    the emitted spec can be rendered and scanned without a cluster, same
    reasoning as build_tenant_deployment.

    Every value derives from the sizing constants at the top of this file, which
    reproduce terraform/main.tf section 9 exactly.
    """
    return client.V1ResourceQuota(
        metadata=client.V1ObjectMeta(
            name=f"{schema_name}-quota",
            namespace=namespace_name,
            labels=build_tenant_isolation_labels(schema_name),
        ),
        spec=client.V1ResourceQuotaSpec(hard={
            "requests.cpu": f"{TENANT_MAX_REPLICAS * POD_CPU_REQUEST_M}m",
            "requests.memory": f"{TENANT_MAX_REPLICAS * POD_MEM_REQUEST_MI}Mi",
            "limits.cpu": f"{TENANT_MAX_REPLICAS * POD_CPU_LIMIT_M}m",
            "limits.memory": f"{TENANT_MAX_REPLICAS * QUOTA_MEM_LIMIT_PER_POD_MI}Mi",
            "pods": str(TENANT_MAX_REPLICAS + QUOTA_POD_SLACK),
        }),
    )


def build_tenant_network_policy(namespace_name: str, schema_name: str):
    """
    Build the tenant NetworkPolicy. PURE, same reasoning as
    build_tenant_resource_quota.

    Deny-by-default ingress with exactly two exceptions. This spec was verified
    byte-identical to Terraform's copy (apart from name, namespace selector and
    provenance labels) — do not restructure it without re-running the
    settled-pod probe in both directions.
    """
    return client.V1NetworkPolicy(
        metadata=client.V1ObjectMeta(
            name=f"{schema_name}-deny-cross-tenant",
            namespace=namespace_name,
            labels=build_tenant_isolation_labels(schema_name),
        ),
        spec=client.V1NetworkPolicySpec(
            # Empty selector = every pod in the namespace.
            pod_selector=client.V1LabelSelector(),
            policy_types=["Ingress"],
            ingress=[
                # 1. The tenant's own namespace, so its pods can talk to each
                #    other. Selects on kubernetes.io/metadata.name, which
                #    Kubernetes sets automatically on every namespace.
                #    Do NOT use `nexus.io/tenant` here: Django-provisioned
                #    namespaces carry `nexus-tenant=<key>` instead, so that
                #    selector would match NOTHING and this rule would silently
                #    strangle the tenant's own pod-to-pod traffic while the site
                #    still served 200 through Traefik — a failure that looks
                #    healthy from outside.
                client.V1NetworkPolicyIngressRule(
                    _from=[
                        client.V1NetworkPolicyPeer(
                            namespace_selector=client.V1LabelSelector(
                                match_labels={"kubernetes.io/metadata.name": namespace_name}
                            ),
                        ),
                    ],
                ),
                # 2. Traefik, so the tenant stays reachable from the internet.
                #
                #    BOTH SELECTORS LIVE IN ONE V1NetworkPolicyPeer ON PURPOSE.
                #    One peer carrying namespace_selector + pod_selector ANDs
                #    them: only Traefik pods, and only in kube-system. Splitting
                #    them into two V1NetworkPolicyPeer entries in this list would
                #    OR them instead and admit EVERY pod in kube-system, quietly
                #    destroying cross-tenant isolation while every probe still
                #    passed. This cost real debugging to get right — do not
                #    "tidy" it into two peers.
                client.V1NetworkPolicyIngressRule(
                    _from=[
                        client.V1NetworkPolicyPeer(
                            namespace_selector=client.V1LabelSelector(
                                match_labels={"kubernetes.io/metadata.name": "kube-system"}
                            ),
                            pod_selector=client.V1LabelSelector(
                                match_labels={"app.kubernetes.io/name": "traefik"}
                            ),
                        ),
                    ],
                ),
            ],
        ),
    )


def ensure_tenant_isolation(core_v1, networking_v1, namespace_name: str, schema_name: str):
    """
    Give a Django-provisioned tenant the same two isolation controls Terraform
    creates for the tenants listed in `var.isolation_only_tenants`:

        {schema}-deny-cross-tenant   NetworkPolicy
        {schema}-quota               ResourceQuota

    Both are byte-compatible with terraform/main.tf section 9, so a namespace
    provisioned through the UI is indistinguishable from one Terraform built.

    IDEMPOTENT AND NON-DESTRUCTIVE: on 409 this does nothing at all — no patch,
    no replace. The eight tenants live today have Terraform-owned copies of
    these exact object names, and redeploying one through the UI must not
    modify them or `terraform plan` would show drift forever. This is a
    deliberate difference from the ConfigMap above, which does replace on 409.

    Returns a dict of {object_name: "created"|"exists"} so the caller can
    surface what actually happened instead of assuming success.
    """
    result = {}

    # --- ResourceQuota -----------------------------------------------------
    quota_name = f"{schema_name}-quota"
    quota = build_tenant_resource_quota(namespace_name, schema_name)
    try:
        core_v1.create_namespaced_resource_quota(namespace=namespace_name, body=quota)
        result[quota_name] = "created"
    except ApiException as e:
        if e.status == 409:
            result[quota_name] = "exists"  # Terraform's, or ours from a previous deploy
        else:
            raise

    # --- NetworkPolicy -----------------------------------------------------
    netpol_name = f"{schema_name}-deny-cross-tenant"
    netpol = build_tenant_network_policy(namespace_name, schema_name)
    try:
        networking_v1.create_namespaced_network_policy(namespace=namespace_name, body=netpol)
        result[netpol_name] = "created"
    except ApiException as e:
        if e.status == 409:
            result[netpol_name] = "exists"
        else:
            raise

    return result


from .registry_auth import pull_secret_allowed as _pull_ok


def tenant_hosts(schema_name):
    """Hostnames a tenant is served on: its own subdomain, plus the bare base
    domain and www.<base> for the ONE tenant named by NEXUS_APEX_TENANT (the
    landing page). Exact match only; unset means nobody gets the apex."""
    hosts = [tenant_host(schema_name)]
    apex = os.environ.get("NEXUS_APEX_TENANT", "").strip().lower()
    if apex and schema_name == apex:
        base = os.environ.get("NEXUS_BASE_DOMAIN", "").strip().strip(".")
        hosts += [base, "www." + base]
    return hosts


def _build_tenant_deployment_base(schema_name: str, html_hash: str, image: str = None, port: int = None, health_path: str = '/', env: dict = None, database: bool = False, secret_names: list = None):
    """
    Build the tenant Deployment. PURE — constructs and returns the object, talks
    to nothing. Extracted from provision_tenant_namespace() on 2026-08-04 so the
    emitted spec can be verified against the live baseline WITHOUT a cluster
    (see nexus-ops/test-provisioner-spec.py).

    `image` is an already-built reference supplied by the tenant. Falsy (None or
    "") means USE THE PLATFORM DEFAULT, TENANT_IMAGE — which is what every
    tenant created before 2026-08-19 has, so their emitted spec is byte-identical
    to what it was before this parameter existed. The default is keyword-optional
    for exactly that reason: every existing caller keeps working untouched.

    THE HARDENING BELOW IS APPLIED IDENTICALLY WHATEVER THE IMAGE IS, AND THAT IS
    THE POINT. A tenant-supplied image runs at uid 10101 with a sealed rootfs,
    ALL capabilities dropped, RuntimeDefault seccomp and no ServiceAccount token,
    and must listen on TENANT_CONTAINER_PORT. An image that cannot live under
    those terms will CrashLoopBackOff, loudly, which is the correct outcome —
    the alternative is per-tenant relaxation of the security context, which
    would make the platform's isolation story depend on what a tenant uploaded.
    Nothing in this function branches on `image` except the image field itself and ONE deliberate
    exception: the placeholder "site" volume and its mount are omitted when a custom image is supplied
    (they would hide the tenant's own files; no security field is involved);
    test-provisioner-spec.py asserts that mechanically.

    WHAT CHANGING THE IMAGE DOES COST, stated rather than hidden: TENANT_IMAGE is
    digest-pinned, and a tenant-supplied floating tag is not. Two deploys months
    apart can then produce different infrastructure from identical inputs, and
    CKV_K8S_14/43 would not be satisfiable for that tenant. This function does
    not refuse an unpinned reference — that is an admission-control policy, and
    the door is deliberately being built before the guard.

    THIS SPEC IS DELIBERATELY BYTE-EQUIVALENT TO terraform/main.tf SECTION 4.
    That is the whole point of SSMRV-WORKLOAD-HANDOFF step 1: when the workload
    is handed to Django, this patch has to be INERT against the object Terraform
    leaves behind, or the handoff rolls ssmrv onto a weaker pod. Every field
    below has a counterpart there. Changing one without changing the other
    re-opens the divergence this migration exists to close.

    The hardening is not decoration — it is what makes the tenant pass the CI
    security gate (CKV_K8S_16/20/22/14/43 and friends):
      * non-root at a high uid, no privilege escalation, ALL capabilities dropped
      * RuntimeDefault seccomp, and no ServiceAccount token mounted
      * read-only root filesystem, with tmpfs for the only two paths nginx
        actually writes (/tmp holds the pid file and every *_temp_path in
        nginx-unprivileged; /var/cache/nginx is created at startup)
      * image pinned by DIGEST, pulled Always — TRUE OF THE DEFAULT IMAGE ONLY.
        A tenant-supplied reference is used as given; pullPolicy stays Always,
        which is what makes a floating tag at least re-resolve on every pod
        start rather than serving a stale cached layer.
    """
    deployment_name = f"{schema_name}-app"

    return client.V1Deployment(
        metadata=client.V1ObjectMeta(name=deployment_name, namespace=f"tenant-{schema_name}"),
        spec=client.V1DeploymentSpec(
            replicas=TENANT_MIN_REPLICAS,
            selector=client.V1LabelSelector(match_labels={"app": deployment_name}),
            template=client.V1PodTemplateSpec(
                metadata=client.V1ObjectMeta(
                    labels={"app": deployment_name},
                    annotations={"nexus/site-hash": html_hash},
                ),
                spec=client.V1PodSpec(
                    # A tenant's nginx never calls the Kubernetes API, so the
                    # projected ServiceAccount token is pure downside: it is a
                    # real API credential mounted into a pod that serves
                    # attacker-supplied HTML. Turning it off removes the
                    # credential rather than trusting nothing to read it
                    # (CKV_K8S_38).
                    automount_service_account_token=False,
                    image_pull_secrets=([client.V1LocalObjectReference(name='ghcr-pull')] if _pull_ok(image, schema_name) else None),
                    # Pod-level: every container here runs as the high uid
                    # above. fs_group makes the mounted ConfigMap readable by
                    # it AND the tmpfs volumes writable — see TENANT_RUN_AS_UID
                    # for why the two values must move together.
                    security_context=client.V1PodSecurityContext(
                        run_as_non_root=True,
                        run_as_user=TENANT_RUN_AS_UID,
                        fs_group=TENANT_RUN_AS_UID,
                        # Confines the container to the container runtime's
                        # default syscall allowlist. Unconfined is the default
                        # otherwise, which leaves the whole syscall surface
                        # reachable (CKV_K8S_31).
                        #
                        # This is the FIELD, deliberately not the old
                        # `seccomp.security.alpha.kubernetes.io/pod` annotation:
                        # that annotation was removed in Kubernetes 1.25 and is
                        # now silently ignored, so it would satisfy a scanner
                        # while confining nothing at all — a scanner passing
                        # over a control that does not exist.
                        seccomp_profile=client.V1SeccompProfile(type="RuntimeDefault"),
                    ),
                    volumes=[
                        # The "site" placeholder page exists for the platform-default image only. A tenant that supplies
                        # its own image serves its own files, and this read-only mount would hide them at nginx's docroot.
                        *([] if image else [client.V1Volume(
                            name="site",
                            config_map=client.V1ConfigMapVolumeSource(name=f"{schema_name}-site"),
                        )]),
                        # Writable scratch for a container whose root filesystem
                        # is sealed. Memory-backed and per-pod, so nothing
                        # survives a restart — the point being that no state
                        # should accumulate in a stateless web tier. Sized
                        # explicitly: a tmpfs is charged against the container's
                        # memory limit, so an unbounded one turns a runaway write
                        # into an OOM kill.
                        client.V1Volume(
                            name="tmp",
                            empty_dir=client.V1EmptyDirVolumeSource(medium="Memory", size_limit="16Mi"),
                        ),
                        client.V1Volume(
                            name="nginx-cache",
                            empty_dir=client.V1EmptyDirVolumeSource(medium="Memory", size_limit="16Mi"),
                        ),
                    ],
                    containers=[
                        client.V1Container(
                            name=deployment_name,
                            # Falsy -> the platform default. This is the ONLY
                            # field in this spec that a tenant can influence.
                            image=image or TENANT_IMAGE,
                            # The image is digest-pinned, so Always costs one
                            # registry HEAD per pod start and guarantees the node
                            # never serves a stale cached layer under a reused tag.
                            image_pull_policy="Always",
                            env=[client.V1EnvVar(name=k, value=str(v)) for k, v in sorted((env or {}).items())] or None,
                            env_from=(([client.V1EnvFromSource(secret_ref=client.V1SecretEnvSource(name=f"{schema_name}-db"))] if database else [])
                                      + ([client.V1EnvFromSource(secret_ref=client.V1SecretEnvSource(name=f"{schema_name}-env"))] if secret_names else [])) or None,
                            ports=[client.V1ContainerPort(
                                container_port=(port or TENANT_CONTAINER_PORT), name="http",
                            )],
                            volume_mounts=[
                                # Read-only: a mounted ConfigMap cannot accept
                                # writes, and nginx has no reason to write into
                                # its own docroot.
                                *([] if image else [client.V1VolumeMount(
                                    name="site", mount_path="/usr/share/nginx/html", read_only=True,
                                )]),
                                client.V1VolumeMount(name="tmp", mount_path="/tmp"),
                                client.V1VolumeMount(name="nginx-cache", mount_path="/var/cache/nginx"),
                            ],
                            # Same constants the ResourceQuota is computed from, so
                            # the quota always admits what these pods declare.
                            resources=client.V1ResourceRequirements(
                                requests={
                                    "cpu": f"{POD_CPU_REQUEST_M}m",
                                    "memory": f"{POD_MEM_REQUEST_MI}Mi",
                                },
                                limits={
                                    "cpu": f"{POD_CPU_LIMIT_M}m",
                                    "memory": f"{POD_MEM_LIMIT_MI}Mi",
                                },
                            ),
                            security_context=client.V1SecurityContext(
                                allow_privilege_escalation=False,
                                read_only_root_filesystem=True,
                                run_as_non_root=True,
                                run_as_user=TENANT_RUN_AS_UID,
                                capabilities=client.V1Capabilities(drop=["ALL"]),
                            ),
                            liveness_probe=client.V1Probe(
                                http_get=client.V1HTTPGetAction(path=(health_path or "/"), port=(port or TENANT_CONTAINER_PORT)),
                                initial_delay_seconds=5,
                                period_seconds=10,
                                failure_threshold=3,
                            ),
                            readiness_probe=client.V1Probe(
                                http_get=client.V1HTTPGetAction(path=(health_path or "/"), port=(port or TENANT_CONTAINER_PORT)),
                                initial_delay_seconds=3,
                                period_seconds=5,
                                failure_threshold=3,
                            ),
                        )
                    ],
                ),
            ),
        ),
    )


import threading as _threading
_ctx = _threading.local()


def _volume_ctx():
    return (getattr(_ctx, "volume_gb", 0) or 0), (getattr(_ctx, "volume_path", "/data") or "/data")


def _hpa_bounds():
    """A tenant with a volume runs ONE replica: a ReadWriteOnce volume written by
    two pods would corrupt data (SQLite, uploads). Everyone else is unchanged."""
    if _volume_ctx()[0]:
        return 1, 1
    return TENANT_MIN_REPLICAS, max(TENANT_MIN_REPLICAS, TENANT_MAX_REPLICAS - (getattr(_ctx, "extra_replicas", 0) or 0))


def build_tenant_deployment(schema_name: str, html_hash: str, image: str = None, port: int = None, health_path: str = '/', env: dict = None, database: bool = False, secret_names: list = None):
    dep = _build_tenant_deployment_base(schema_name, html_hash, image=image, port=port, health_path=health_path,
                                        env=env, database=database, secret_names=secret_names)
    gb, path = _volume_ctx()
    if gb and image:
        spec = dep.spec.template.spec
        spec.volumes = list(spec.volumes or []) + [client.V1Volume(
            name="data",
            persistent_volume_claim=client.V1PersistentVolumeClaimVolumeSource(claim_name=f"{schema_name}-data"))]
        c = spec.containers[0]
        c.volume_mounts = list(c.volume_mounts or []) + [client.V1VolumeMount(name="data", mount_path=path)]
        dep.spec.replicas = 1
        dep.spec.strategy = client.V1DeploymentStrategy(type="Recreate")
    if getattr(_ctx, "has_extras", False):
        # A service named `api` would otherwise inject API_PORT=tcp://... into every pod.
        dep.spec.template.spec.enable_service_links = False
    return dep


def _ensure_tenant_volume(schema_name, gb):
    core_v1 = get_k8s_clients()[0]
    res_cls = getattr(client, "V1VolumeResourceRequirements", client.V1ResourceRequirements)
    ns = f"tenant-{schema_name}"
    pvc = client.V1PersistentVolumeClaim(
        metadata=client.V1ObjectMeta(name=f"{schema_name}-data", namespace=ns),
        spec=client.V1PersistentVolumeClaimSpec(
            access_modes=["ReadWriteOnce"], resources=res_cls(requests={"storage": f"{int(gb)}Gi"})))
    try:
        core_v1.create_namespaced_persistent_volume_claim(namespace=ns, body=pvc)
    except ApiException as e:
        if e.status != 409:
            raise


def build_tenant_service(schema_name: str, port: int = None):
    """
    Build the tenant Service. PURE, same reasoning as build_tenant_deployment.

    port 80 -> targetPort 8080: the cluster-facing port is unchanged (the Ingress
    still routes to port 80), only the container behind it moved to the
    unprivileged port. Matches terraform/main.tf section 5.
    """
    deployment_name = f"{schema_name}-app"

    return client.V1Service(
        metadata=client.V1ObjectMeta(name=f"{schema_name}-svc", namespace=f"tenant-{schema_name}"),
        spec=client.V1ServiceSpec(
            selector={"app": deployment_name},
            ports=[client.V1ServicePort(port=80, target_port=(port or TENANT_CONTAINER_PORT))],
        ),
    )


def spawn_service_rollout(schema_name: str):
    """
    Spawn `manage.py roll_out_tenant_service <schema>` DETACHED and return at once.

    start_new_session=True puts it in its own session and process group, so it
    survives this request finishing and is not killed by signals aimed at the
    backend's group. stdout/stderr are deliberately INHERITED — the unit sends
    those to logs/backend.log, which is where anyone debugging a redeploy is
    already looking. stdin is closed.

    A FAILURE TO SPAWN IS RAISED, NOT SWALLOWED, and that is the important
    decision here (hard rule #2). The Deployment has already been patched by the
    time we get here, so if nothing ever patches the Service, the rollout
    finishes with every pod on the new port while the Service still points at
    the old one — the tenant breaks a few seconds AFTER an HTTP 200 said it
    deployed. Failing the request loudly is strictly better than reporting
    success over that.
    """
    manage_py = Path(__file__).resolve().parents[1] / "manage.py"
    cmd = [sys.executable, str(manage_py), "roll_out_tenant_service", schema_name]

    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(manage_py.parent),
            env=os.environ.copy(),   # carries KUBECONFIG from the systemd unit
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as e:
        raise RuntimeError(
            f"[nexus] FAILED to spawn the service rollout for {schema_name}: {e}. "
            f"The Deployment WAS patched, so its Service still targets the OLD port and "
            f"this tenant will break as soon as the rollout completes. Run by hand: "
            f"{' '.join(cmd)}"
        ) from e

    print(
        f"[nexus] {schema_name}: deployment patched; service patch handed to "
        f"roll_out_tenant_service (pid {proc.pid}, detached) — it waits for the rollout "
        f"first so targetPort never moves ahead of the pods",
        flush=True,
    )
    return proc


def _provision_tenant_namespace_base(schema_name: str, site_html: str = "", image: str = None, port: int = None, health_path: str = '/', env: dict = None, database: bool = False, secret_env: dict = None, secret_names: list = None):
    """
    Creates a real Kubernetes namespace + Deployment + Service for a tenant.
    This is what makes 'Deploying containers... Starting pods...' real.
    """
    core_v1, apps_v1, autoscaling_v1, networking_v1, custom_api = get_k8s_clients()
    namespace_name = f"tenant-{schema_name}"

    # 1. Create the namespace — this is the real isolation boundary
    ns_body = client.V1Namespace(
        metadata=client.V1ObjectMeta(name=namespace_name, labels={"nexus-tenant": schema_name, **({"nexus-db-client": "true"} if database else {})})
    )
    try:
        core_v1.create_namespace(ns_body)
    except ApiException as e:
        if e.status != 409:  # 409 = already exists, safe to ignore for idempotency
            raise

    # 1.5b Operator access: bind the backend to the operator ClusterRole INSIDE this namespace only,
    #      so the Infrastructure actions (scale, surge, kill pod) work here and nowhere else.
    _subj = getattr(client, "RbacV1Subject", None) or client.V1Subject
    _rb = client.V1RoleBinding(
        metadata=client.V1ObjectMeta(name="nexus-operator", namespace=namespace_name),
        subjects=[_subj(kind="ServiceAccount", name="nexus-backend", namespace="nexus")],
        role_ref=client.V1RoleRef(api_group="rbac.authorization.k8s.io", kind="ClusterRole", name="nexus-tenant-operator"),
    )
    try:
        client.RbacAuthorizationV1Api().create_namespaced_role_binding(namespace=namespace_name, body=_rb)
    except ApiException as e:
        if e.status != 409:
            raise

    # 1.6 Isolation controls — NetworkPolicy + ResourceQuota.
    #     Deliberately BEFORE the workload below: a tenant is never briefly
    #     reachable from other tenants during provisioning. Before this existed,
    #     every UI-created tenant came up with neither control and stayed that
    #     way until a human added it to terraform.tfvars by hand.
    isolation = ensure_tenant_isolation(core_v1, networking_v1, namespace_name, schema_name)
    # Logged, not assumed: shows created/exists per object in the backend log.
    print(f"[nexus] isolation for {namespace_name}: {isolation}", flush=True)

    # 1.5 ConfigMap holding the tenant's website HTML. Mounted into nginx below
    #     so the pod serves THEIR page instead of the default nginx welcome.
    default_html = f"<!doctype html><html><head><meta charset='utf-8'><title>{schema_name}</title></head><body style='font-family:sans-serif;text-align:center;padding:60px'><h1>{schema_name} is live on NEXUS</h1><p>This tenant was provisioned automatically.</p></body></html>"
    import hashlib
    html_hash = hashlib.sha256((site_html or default_html).encode()).hexdigest()[:16]
    cm_body = client.V1ConfigMap(
        metadata=client.V1ObjectMeta(name=f"{schema_name}-site", namespace=namespace_name),
        data={"index.html": site_html or default_html},
    )
    try:
        core_v1.create_namespaced_config_map(namespace=namespace_name, body=cm_body)
    except ApiException as e:
        if e.status == 409:
            core_v1.replace_namespaced_config_map(name=f"{schema_name}-site", namespace=namespace_name, body=cm_body)
        else:
            raise

    # 1.7 Per-tenant database (opt-in). The password exists only in a Secret in this namespace.
    #     A redeploy finds the role already there and leaves the Secret alone, so a running pod
    #     never has its password rotated underneath it.
    if database:
        from . import tenant_db
        _pw = tenant_db.ensure_role(schema_name)
        if _pw:
            _sec = client.V1Secret(metadata=client.V1ObjectMeta(name=f"{schema_name}-db", namespace=namespace_name),
                                   type="Opaque", string_data=tenant_db.secret_data(schema_name, _pw))
            try:
                core_v1.create_namespaced_secret(namespace=namespace_name, body=_sec)
            except ApiException as e:
                if e.status == 409:
                    core_v1.replace_namespaced_secret(name=f"{schema_name}-db", namespace=namespace_name, body=_sec)
                else:
                    raise

    # 2. Create a Deployment — the actual pods for this tenant
    deployment_name = f"{schema_name}-app"
    # Falsy image -> TENANT_IMAGE, so a tenant provisioned before this parameter
    # existed emits exactly the spec it always did.
    deployment = build_tenant_deployment(schema_name, html_hash, image=image, port=port, health_path=health_path, env=env, database=database, secret_names=secret_names)
    if secret_names:
        import hashlib as _h
        deployment.spec.template.metadata.annotations['nexus/secret-names'] = _h.sha256(','.join(secret_names).encode()).hexdigest()[:16]
    # Secret values: written only when supplied. Replaces the whole Secret, so omitted names disappear.
    if secret_env is not None:
        _sname = f"{schema_name}-env"
        _sec = client.V1Secret(metadata=client.V1ObjectMeta(name=_sname, namespace=namespace_name), type="Opaque", string_data=secret_env)
        try:
            core_v1.create_namespaced_secret(namespace=namespace_name, body=_sec)
        except ApiException as e:
            if e.status == 409:
                _sec.data = None
                core_v1.replace_namespaced_secret(name=_sname, namespace=namespace_name, body=_sec)
            else:
                raise
    if image and _pull_ok(image, schema_name):
        from .registry_auth import ensure_pull_secret
        ensure_pull_secret(core_v1, namespace_name)
    try:
        apps_v1.create_namespaced_deployment(namespace=namespace_name, body=deployment)
    except ApiException as e:
        if e.status == 409:
            # Redeploy: patch so the new site-hash annotation rolls the pods,
            # remounting the refreshed ConfigMap so updated HTML goes live.
            # REPLACE, not patch: a patch merges env lists by name, so a variable
            # removed in the form stayed in the pod. Keep the live replica count,
            # because the HPA owns that field.
            _live = apps_v1.read_namespaced_deployment(name=deployment_name, namespace=namespace_name)
            if _live.spec and _live.spec.replicas:
                deployment.spec.replicas = _live.spec.replicas
            apps_v1.replace_namespaced_deployment(
                name=deployment_name, namespace=namespace_name, body=deployment
            )
        else:
            raise

    # 3. Create a Service — exposes the pods inside the cluster
    service = build_tenant_service(schema_name, port=port)
    try:
        core_v1.create_namespaced_service(namespace=namespace_name, body=service)
    except ApiException as e:
        if e.status == 409:
            # REDEPLOY. The Service patch is NOT done here — it is handed to
            # `manage.py roll_out_tenant_service`, spawned detached below.
            #
            # Why, in one line: patching it here moves targetPort 80 -> 8080
            # while every running pod is still listening on :80, because the
            # Deployment patch above returns as soon as the API server accepts
            # it and long before any pod rolls. Every endpoint then points at a
            # closed port and the tenant is HARD DOWN for the length of a
            # rollout — 7.16s measured floor (Phase 3) — fired by an ordinary UI
            # site-HTML edit. Full analysis in commit 6aea103 and in
            # nexus-ops/SSMRV-WORKLOAD-HANDOFF.md.
            #
            # And NOT by waiting here instead: this function runs inside an HTTP
            # request, so a blocking rollout wait holds a worker for the whole
            # rollout. The request must return as fast as it does today.
            spawn_service_rollout(schema_name)
        else:
            raise

    # 4. HPA — this is what makes "50,000 users arrive" real instead of animated
    hpa = client.V2HorizontalPodAutoscaler(
        metadata=client.V1ObjectMeta(name=f"{schema_name}-hpa", namespace=namespace_name),
        spec=client.V2HorizontalPodAutoscalerSpec(
            scale_target_ref=client.V2CrossVersionObjectReference(
                api_version="apps/v1",
                kind="Deployment",
                name=deployment_name,
            ),
            # Shared with the quota's `pods` ceiling — see the constants block.
            min_replicas=_hpa_bounds()[0],
            max_replicas=_hpa_bounds()[1],
            metrics=[
                client.V2MetricSpec(
                    type="Resource",
                    resource=client.V2ResourceMetricSource(
                        name="cpu",
                        target=client.V2MetricTarget(
                            type="Utilization",
                            average_utilization=50,  # scale up once pods average 50% CPU
                        ),
                    ),
                )
            ],
        )
    )
    try:
        autoscaling_v1.create_namespaced_horizontal_pod_autoscaler(namespace=namespace_name, body=hpa)
    except ApiException as e:
        if e.status != 409:
            raise
    # Tenant TLS is terminated at the Cloudflare edge (wildcard -> tunnel -> Traefik, plain
    # HTTP), so no cert-manager Certificate and no tls block. One host per tenant.
    ingress = client.V1Ingress(
        metadata=client.V1ObjectMeta(
            name=f"{schema_name}-ingress",
            namespace=namespace_name,
        ),
        spec=client.V1IngressSpec(
            rules=[
                client.V1IngressRule(
                    host=tenant_host(schema_name),
                    http=client.V1HTTPIngressRuleValue(
                        paths=[
                            client.V1HTTPIngressPath(
                                path="/",
                                path_type="Prefix",
                                backend=client.V1IngressBackend(
                                    service=client.V1IngressServiceBackend(
                                        name=f"{schema_name}-svc",
                                        port=client.V1ServiceBackendPort(number=80),
                                    )
                                ),
                            )
                        ]
                    ),
                ),
            ]
        ),
    )
    import copy as _copy
    for _h in tenant_hosts(schema_name)[1:]:
        _r = _copy.deepcopy(ingress.spec.rules[0])
        _r.host = _h
        ingress.spec.rules.append(_r)
    try:
        networking_v1.create_namespaced_ingress(namespace=namespace_name, body=ingress)
    except ApiException as e:
        if e.status != 409:
            raise

    return namespace_name


EXTRA_LABEL = "nexus-extra-service"


def _ensure_pvc(schema_name, pvc_name, gb):
    core_v1 = get_k8s_clients()[0]
    ns = f"tenant-{schema_name}"
    res_cls = getattr(client, "V1VolumeResourceRequirements", client.V1ResourceRequirements)
    pvc = client.V1PersistentVolumeClaim(
        metadata=client.V1ObjectMeta(name=pvc_name, namespace=ns),
        spec=client.V1PersistentVolumeClaimSpec(access_modes=["ReadWriteOnce"], resources=res_cls(requests={"storage": f"{int(gb)}Gi"})))
    try:
        core_v1.create_namespaced_persistent_volume_claim(namespace=ns, body=pvc)
    except ApiException as e:
        if e.status != 409:
            raise


def _apply_extra_services(schema_name, services, database, secret_names):
    """Internal services of a tenant: each is `<tenant>-<name>` (Deployment) and `<name>` (Service),
    so one service reaches another at http://<name>:<port>. The pod spec is the SAME builder the
    main app uses (identical hardening) with only names, replicas and an optional volume changed."""
    core_v1, apps_v1, autoscaling_v1, _net, _custom = get_k8s_clients()
    ns = f"tenant-{schema_name}"
    want = {s["name"] for s in services}
    try:
        for d in apps_v1.list_namespaced_deployment(ns, label_selector=EXTRA_LABEL).items:
            if (d.metadata.labels or {}).get(EXTRA_LABEL) not in want:
                apps_v1.delete_namespaced_deployment(d.metadata.name, ns)
        for sv in core_v1.list_namespaced_service(ns, label_selector=EXTRA_LABEL).items:
            if (sv.metadata.labels or {}).get(EXTRA_LABEL) not in want:
                core_v1.delete_namespaced_service(sv.metadata.name, ns)
    except ApiException as e:
        if want:
            raise
        print(f"[nexus] {schema_name}: could not check for removed services ({e.status}); skipping", flush=True)
    if not services:
        _apply_exposure(schema_name, [])
        return
    if not _volume_ctx()[0]:
        mx = max(TENANT_MIN_REPLICAS, TENANT_MAX_REPLICAS - sum(int(s.get("replicas") or 1) for s in services))
        try:
            autoscaling_v1.patch_namespaced_horizontal_pod_autoscaler(
                name=f"{schema_name}-hpa", namespace=ns, body={"spec": {"maxReplicas": mx}})
        except ApiException as e:
            print(f"[nexus] {schema_name}: could not lower the autoscaler ceiling ({e.status}); extras share the quota", flush=True)
    if any(_pull_ok(s["image_resolved"], schema_name) for s in services):
        from .registry_auth import ensure_pull_secret
        ensure_pull_secret(core_v1, ns)
    for s in services:
        name, dname = s["name"], f"{schema_name}-{s['name']}"
        dep = _build_tenant_deployment_base(schema_name, "extra", image=s["image_resolved"], port=s["port"],
                                            health_path=s["health_path"], env=s["env"], database=database,
                                            secret_names=secret_names)
        dep.metadata.name = dname
        dep.metadata.labels = {EXTRA_LABEL: name}
        dep.spec.selector.match_labels = {"app": dname}
        dep.spec.template.metadata.labels = {"app": dname}
        pod = dep.spec.template.spec
        pod.enable_service_links = False
        pod.containers[0].name = dname
        dep.spec.replicas = int(s.get("replicas") or 1)
        if s.get("volume_gb"):
            pvc_name = f"{dname}-data"
            _ensure_pvc(schema_name, pvc_name, s["volume_gb"])
            pod.volumes = list(pod.volumes or []) + [client.V1Volume(
                name="data", persistent_volume_claim=client.V1PersistentVolumeClaimVolumeSource(claim_name=pvc_name))]
            pod.containers[0].volume_mounts = list(pod.containers[0].volume_mounts or []) + [
                client.V1VolumeMount(name="data", mount_path=s["volume_path"])]
            dep.spec.replicas = 1
            dep.spec.strategy = client.V1DeploymentStrategy(type="Recreate")
        try:
            apps_v1.create_namespaced_deployment(namespace=ns, body=dep)
        except ApiException as e:
            if e.status != 409:
                raise
            apps_v1.replace_namespaced_deployment(name=dname, namespace=ns, body=dep)
        svc = build_tenant_service(schema_name, port=s["port"])
        svc.metadata.name = name
        svc.metadata.labels = {EXTRA_LABEL: name}
        svc.spec.selector = {"app": dname}
        svc.spec.ports = [client.V1ServicePort(port=s["port"], target_port=s["port"])]
        try:
            core_v1.create_namespaced_service(namespace=ns, body=svc)
        except ApiException as e:
            if e.status != 409:
                raise
            live = core_v1.read_namespaced_service(name, ns)
            same = (live.spec.selector == {"app": dname}
                    and [(x.port, x.target_port) for x in (live.spec.ports or [])] == [(s["port"], s["port"])])
            if not same:
                core_v1.delete_namespaced_service(name, ns)
                core_v1.create_namespaced_service(namespace=ns, body=svc)
    _apply_exposure(schema_name, services)


EXPOSE_LABEL = "nexus-expose-service"
EXPOSE_POLICY = "tcp-expose"


def _apply_exposure(schema_name, services):
    """Raw TCP/UDP ports. k3s servicelb opens each public port on every node for a LoadBalancer Service
    named `<name>-pub`; an additive NetworkPolicy `tcp-expose` admits ONLY the servicelb pods of this
    tenant's public Services, on exactly the exposed ports. deny-cross-tenant is never touched."""
    core_v1, _apps, _hpa, net_v1, _custom = get_k8s_clients()
    ns = f"tenant-{schema_name}"
    want = {s["name"]: (s.get("expose") or []) for s in (services or []) if s.get("expose")}
    for sv in core_v1.list_namespaced_service(ns, label_selector=EXPOSE_LABEL).items:
        if (sv.metadata.labels or {}).get(EXPOSE_LABEL) not in want:
            core_v1.delete_namespaced_service(sv.metadata.name, ns)
    if not want:
        try:
            net_v1.delete_namespaced_network_policy(EXPOSE_POLICY, ns)
        except ApiException as e:
            if e.status != 404:
                raise
        return
    for name, ex in want.items():
        pub = f"{name}-pub"
        ports = [client.V1ServicePort(name=f"p{x['public_port']}-{x['protocol'].lower()}", port=x["public_port"],
                                      target_port=x["port"], protocol=x["protocol"]) for x in ex]
        svc = client.V1Service(
            metadata=client.V1ObjectMeta(name=pub, namespace=ns, labels={EXPOSE_LABEL: name}),
            spec=client.V1ServiceSpec(type="LoadBalancer", selector={"app": f"{schema_name}-{name}"}, ports=ports))
        try:
            core_v1.create_namespaced_service(namespace=ns, body=svc)
        except ApiException as e:
            if e.status != 409:
                raise
            live = core_v1.read_namespaced_service(pub, ns)
            have = {(p.port, p.target_port, p.protocol) for p in (live.spec.ports or [])}
            need = {(x["public_port"], x["port"], x["protocol"]) for x in ex}
            if have != need or live.spec.selector != {"app": f"{schema_name}-{name}"}:
                core_v1.delete_namespaced_service(pub, ns)
                core_v1.create_namespaced_service(namespace=ns, body=svc)
    pol = client.V1NetworkPolicy(
        metadata=client.V1ObjectMeta(name=EXPOSE_POLICY, namespace=ns, labels=build_tenant_isolation_labels(schema_name)),
        spec=client.V1NetworkPolicySpec(
            pod_selector=client.V1LabelSelector(match_expressions=[client.V1LabelSelectorRequirement(
                key="app", operator="In", values=[f"{schema_name}-{n}" for n in want])]),
            policy_types=["Ingress"],
            ingress=[client.V1NetworkPolicyIngressRule(
                # ONE peer carries both selectors (ANDed): only servicelb pods, only in kube-system,
                # only for this tenant's own public Services.
                _from=[client.V1NetworkPolicyPeer(
                    namespace_selector=client.V1LabelSelector(match_labels={"kubernetes.io/metadata.name": "kube-system"}),
                    pod_selector=client.V1LabelSelector(
                        match_labels={"svccontroller.k3s.cattle.io/svcnamespace": ns},
                        match_expressions=[client.V1LabelSelectorRequirement(
                            key="svccontroller.k3s.cattle.io/svcname", operator="In", values=[f"{n}-pub" for n in want])]))],
                ports=[client.V1NetworkPolicyPort(port=p, protocol=pr)
                       for p, pr in sorted({(x["port"], x["protocol"]) for ex in want.values() for x in ex})])]))
    try:
        net_v1.create_namespaced_network_policy(namespace=ns, body=pol)
    except ApiException as e:
        if e.status != 409:
            raise
        net_v1.replace_namespaced_network_policy(EXPOSE_POLICY, ns, pol)


def provision_tenant_namespace(schema_name: str, site_html: str = "", image: str = None, port: int = None, health_path: str = '/', env: dict = None, database: bool = False, secret_env: dict = None, secret_names: list = None, volume_gb: int = 0, volume_path: str = '/data', services: list = None):
    gb = int(volume_gb or 0) if image else 0
    _ctx.volume_gb, _ctx.volume_path = gb, (volume_path or "/data")
    _ctx.has_extras = bool(services)
    _ctx.extra_replicas = sum(int(x.get("replicas") or 1) for x in (services or []))
    try:
        result = _provision_tenant_namespace_base(schema_name, site_html=site_html, image=image, port=port,
                                                  health_path=health_path, env=env, database=database,
                                                  secret_env=secret_env, secret_names=secret_names)
        if gb:
            _ensure_tenant_volume(schema_name, gb)
        if services is not None:
            _apply_extra_services(schema_name, services, database, secret_names)
        return result
    finally:
        _ctx.volume_gb, _ctx.volume_path = 0, "/data"
        _ctx.has_extras, _ctx.extra_replicas = False, 0


def deprovision_tenant_namespace(schema_name: str):
    """
    Deletes the tenant's entire Kubernetes namespace. Namespace deletion
    cascades to pods, deployments, services, ingresses, HPAs, ConfigMaps
    and certificates inside it. Returns (ok, message).
    """
    core_v1, apps_v1, autoscaling_v1, networking_v1, custom_api = get_k8s_clients()
    namespace_name = f"tenant-{schema_name}"
    try:
        core_v1.delete_namespace(name=namespace_name)
        return True, f"namespace {namespace_name} deleting"
    except ApiException as e:
        if e.status == 404:
            return True, f"namespace {namespace_name} already gone"
        return False, f"namespace delete failed: {e.status} {e.reason}"
