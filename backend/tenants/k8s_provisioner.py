from kubernetes import client, config
from kubernetes.client.rest import ApiException


def get_k8s_clients():
    """Load kubeconfig and return API clients we need."""
    config.load_kube_config()  # reads ~/.kube/config
    return client.CoreV1Api(), client.AppsV1Api(), client.AutoscalingV2Api(), client.NetworkingV1Api(), client.CustomObjectsApi()


def provision_tenant_namespace(schema_name: str):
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

    # 2. Create a Deployment — the actual pods for this tenant
    #    Using a lightweight nginx placeholder for now — this becomes your real
    #    tenant workload once Phase 6's frontend exists. The mechanism is what matters.
    deployment_name = f"{schema_name}-app"
    deployment = client.V1Deployment(
        metadata=client.V1ObjectMeta(name=deployment_name, namespace=namespace_name),
        spec=client.V1DeploymentSpec(
            replicas=2,
            selector=client.V1LabelSelector(match_labels={"app": deployment_name}),
            template=client.V1PodTemplateSpec(
                metadata=client.V1ObjectMeta(labels={"app": deployment_name}),
                spec=client.V1PodSpec(containers=[
                    client.V1Container(
                        name=deployment_name,
                        image="nginx:alpine",
                        ports=[client.V1ContainerPort(container_port=80)],
                        resources=client.V1ResourceRequirements(
                            requests={"cpu": "50m", "memory": "64Mi"},
                            limits={"cpu": "200m", "memory": "128Mi"},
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
        if e.status != 409:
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
            min_replicas=2,
            max_replicas=10,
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
                )
            ]
        ),
    )
    try:
        networking_v1.create_namespaced_ingress(namespace=namespace_name, body=ingress)
    except ApiException as e:
        if e.status != 409:
            raise

    return namespace_name
