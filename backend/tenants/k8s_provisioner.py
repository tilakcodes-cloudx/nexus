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

# Deliberately 2x the container's 128Mi limit, mirroring section 9's
# `max_replicas * 256Mi`. Kept as-is rather than "corrected" so the two
# provisioning paths produce identical quotas.
QUOTA_MEM_LIMIT_PER_POD_MI = 256
POD_MEM_LIMIT_MI = 128

# Spare pod slots for rolling updates and one-off Jobs (e.g. the surge load
# generator) on top of a fully scaled-out tenant.
QUOTA_POD_SLACK = 5


def get_k8s_clients():
    """Load kubeconfig and return API clients we need."""
    config.load_kube_config()  # reads ~/.kube/config
    return client.CoreV1Api(), client.AppsV1Api(), client.AutoscalingV2Api(), client.NetworkingV1Api(), client.CustomObjectsApi()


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

    # Provenance labels — distinct from Terraform's
    # (managed-by=terraform / provisioned-by=gitops) so `kubectl get netpol -A
    # --show-labels` tells you which path owns any given object.
    labels = {
        "app.kubernetes.io/part-of": "nexus",
        "app.kubernetes.io/managed-by": "nexus-provisioner",
        "nexus.io/provisioned-by": "django",
        "nexus.io/tenant": schema_name,
    }

    # --- ResourceQuota -----------------------------------------------------
    quota_name = f"{schema_name}-quota"
    quota = client.V1ResourceQuota(
        metadata=client.V1ObjectMeta(name=quota_name, namespace=namespace_name, labels=labels),
        spec=client.V1ResourceQuotaSpec(hard={
            "requests.cpu": f"{TENANT_MAX_REPLICAS * POD_CPU_REQUEST_M}m",
            "requests.memory": f"{TENANT_MAX_REPLICAS * POD_MEM_REQUEST_MI}Mi",
            "limits.cpu": f"{TENANT_MAX_REPLICAS * POD_CPU_LIMIT_M}m",
            "limits.memory": f"{TENANT_MAX_REPLICAS * QUOTA_MEM_LIMIT_PER_POD_MI}Mi",
            "pods": str(TENANT_MAX_REPLICAS + QUOTA_POD_SLACK),
        }),
    )
    try:
        core_v1.create_namespaced_resource_quota(namespace=namespace_name, body=quota)
        result[quota_name] = "created"
    except ApiException as e:
        if e.status == 409:
            result[quota_name] = "exists"  # Terraform's, or ours from a previous deploy
        else:
            raise

    # --- NetworkPolicy -----------------------------------------------------
    # Deny-by-default ingress with exactly two exceptions.
    netpol_name = f"{schema_name}-deny-cross-tenant"
    netpol = client.V1NetworkPolicy(
        metadata=client.V1ObjectMeta(name=netpol_name, namespace=namespace_name, labels=labels),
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
    try:
        networking_v1.create_namespaced_network_policy(namespace=namespace_name, body=netpol)
        result[netpol_name] = "created"
    except ApiException as e:
        if e.status == 409:
            result[netpol_name] = "exists"
        else:
            raise

    return result


def provision_tenant_namespace(schema_name: str, site_html: str = ""):
    """
    Creates a real Kubernetes namespace + Deployment + Service for a tenant.
    This is what makes 'Deploying containers... Starting pods...' real.
    """
    core_v1, apps_v1, autoscaling_v1, networking_v1, custom_api = get_k8s_clients()
    namespace_name = f"tenant-{schema_name}"

    # 1. Create the namespace — this is the real isolation boundary
    ns_body = client.V1Namespace(
        metadata=client.V1ObjectMeta(name=namespace_name, labels={"nexus-tenant": schema_name})
    )
    try:
        core_v1.create_namespace(ns_body)
    except ApiException as e:
        if e.status != 409:  # 409 = already exists, safe to ignore for idempotency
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

    # 2. Create a Deployment — the actual pods for this tenant
    #    Using a lightweight nginx placeholder for now — this becomes your real
    #    tenant workload once Phase 6's frontend exists. The mechanism is what matters.
    deployment_name = f"{schema_name}-app"
    deployment = client.V1Deployment(
        metadata=client.V1ObjectMeta(name=deployment_name, namespace=namespace_name),
        spec=client.V1DeploymentSpec(
            replicas=TENANT_MIN_REPLICAS,
            selector=client.V1LabelSelector(match_labels={"app": deployment_name}),
            template=client.V1PodTemplateSpec(
                metadata=client.V1ObjectMeta(
                    labels={"app": deployment_name},
                    annotations={"nexus/site-hash": html_hash},
                ),
                spec=client.V1PodSpec(volumes=[client.V1Volume(name="site", config_map=client.V1ConfigMapVolumeSource(name=f"{schema_name}-site"))], containers=[
                    client.V1Container(
                        name=deployment_name,
                        image="nginx:alpine",
                        ports=[client.V1ContainerPort(container_port=80)],
                        volume_mounts=[client.V1VolumeMount(
                            name="site", mount_path="/usr/share/nginx/html", read_only=True,
                        )],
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
                        liveness_probe=client.V1Probe(
                            http_get=client.V1HTTPGetAction(path="/", port=80),
                            initial_delay_seconds=5,
                            period_seconds=10,
                            failure_threshold=3,
                        ),
                        readiness_probe=client.V1Probe(
                            http_get=client.V1HTTPGetAction(path="/", port=80),
                            initial_delay_seconds=2,
                            period_seconds=5,
                            failure_threshold=3,
                        ),
                    )
                ])
            )
        )
    )
    try:
        apps_v1.create_namespaced_deployment(namespace=namespace_name, body=deployment)
    except ApiException as e:
        if e.status == 409:
            # Redeploy: patch so the new site-hash annotation rolls the pods,
            # remounting the refreshed ConfigMap so updated HTML goes live.
            apps_v1.patch_namespaced_deployment(
                name=deployment_name, namespace=namespace_name, body=deployment
            )
        else:
            raise

    # 3. Create a Service — exposes the pods inside the cluster
    service = client.V1Service(
        metadata=client.V1ObjectMeta(name=f"{schema_name}-svc", namespace=namespace_name),
        spec=client.V1ServiceSpec(
            selector={"app": deployment_name},
            ports=[client.V1ServicePort(port=80, target_port=80)],
        )
    )
    try:
        core_v1.create_namespaced_service(namespace=namespace_name, body=service)
    except ApiException as e:
        if e.status != 409:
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
            min_replicas=TENANT_MIN_REPLICAS,
            max_replicas=TENANT_MAX_REPLICAS,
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
    # 4.5 Certificate — cert-manager watches this and generates a real TLS cert + secret
    certificate = {
        "apiVersion": "cert-manager.io/v1",
        "kind": "Certificate",
        "metadata": {
            "name": f"{schema_name}-tls",
            "namespace": namespace_name,
        },
        "spec": {
            "secretName": f"{schema_name}-tls-secret",
            "dnsNames": [f"{schema_name}.nexus.local"],
            "issuerRef": {
                "name": "nexus-selfsigned-issuer",
                "kind": "ClusterIssuer",
            },
        },
    }
    try:
        custom_api.create_namespaced_custom_object(
            group="cert-manager.io",
            version="v1",
            namespace=namespace_name,
            plural="certificates",
            body=certificate,
        )
    except ApiException as e:
        if e.status != 409:
            raise

    # 5. Ingress — routes {subdomain}.nexus.local to this tenant's Service
    ingress = client.V1Ingress(
        metadata=client.V1ObjectMeta(
            name=f"{schema_name}-ingress",
            namespace=namespace_name,
        ),
        spec=client.V1IngressSpec(
            tls=[
                client.V1IngressTLS(
                    hosts=[f"{schema_name}.nexus.local"],
                    secret_name=f"{schema_name}-tls-secret",
                )
            ],
            rules=[
                client.V1IngressRule(
                    host=f"{schema_name}.nexus.local",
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
                # Public subdomain — Cloudflare terminates TLS at the edge and
                # forwards plain HTTP to Traefik, so this host needs no cluster cert.
                client.V1IngressRule(
                    host=f"{schema_name}.orcanexus.online",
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
    try:
        networking_v1.create_namespaced_ingress(namespace=namespace_name, body=ingress)
    except ApiException as e:
        if e.status != 409:
            raise

    return namespace_name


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
