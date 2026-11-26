"""Registry credentials for NEXUS-built (private) images.

A read-only GHCR token reaches the backend as GHCR_PULL_DOCKERCONFIG (an env var
resolved by the kubelet from the ghcr-pull Secret), so the backend never needs
RBAC to READ secrets. It only writes copies where they are needed.

Scope is deliberately narrow:
  * scanner: may read any image under nexus-build-
  * tenant pods: only their OWN image, nexus-build-<schema>, so one tenant can
    never pull another tenant's build or a platform image.
"""
import os
from kubernetes import client
from kubernetes.client.rest import ApiException

REGISTRY_PREFIX = os.environ.get('NEXUS_BUILD_REGISTRY_PREFIX', 'ghcr.io/tilakcodes-cloudx/nexus-build-')
PULL_SECRET_NAME = 'ghcr-pull'


def is_private_ref(image):
    return isinstance(image, str) and image.strip().startswith(REGISTRY_PREFIX)


def pull_secret_allowed(image, schema_name):
    if not (isinstance(image, str) and schema_name):
        return False
    image = image.strip()
    own = REGISTRY_PREFIX + schema_name
    return image.startswith(own + '@') or image.startswith(own + ':')


def ensure_pull_secret(core_v1, namespace):
    cfg = os.environ.get('GHCR_PULL_DOCKERCONFIG', '')
    if not cfg:
        raise RuntimeError('GHCR_PULL_DOCKERCONFIG is not set on the backend')
    body = client.V1Secret(
        metadata=client.V1ObjectMeta(name=PULL_SECRET_NAME, namespace=namespace),
        type='kubernetes.io/dockerconfigjson',
        string_data={'.dockerconfigjson': cfg})
    try:
        core_v1.create_namespaced_secret(namespace=namespace, body=body)
    except ApiException as e:
        if e.status == 409:
            core_v1.replace_namespaced_secret(name=PULL_SECRET_NAME, namespace=namespace, body=body)
        else:
            raise
