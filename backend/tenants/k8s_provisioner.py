from kubernetes import client, config
from kubernetes.client.rest import ApiException


def get_k8s_clients():
    """Load kubeconfig and return API clients we need."""
    config.load_kube_config()  # reads ~/.kube/config
    return client.CoreV1Api(), client.AppsV1Api()


def provision_tenant_namespace(schema_name: str):
    """
    Creates a real Kubernetes namespace + Deployment + Service for a tenant.
    This is what makes 'Deploying containers... Starting pods...' real.
    """
    core_v1, apps_v1 = get_k8s_clients()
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

    return namespace_name
