variable "kubeconfig_path" {
  description = "Path to the kubeconfig used to reach the NEXUS k3s cluster."
  type        = string
  default     = "~/.kube/config"
}

variable "tenants" {
  description = <<-EOT
    The full tenant registry for the NEXUS platform.

    This map IS the source of truth. Adding an entry here and running
    `terraform apply` provisions a complete, isolated tenant:
    namespace + deployment + service + horizontal pod autoscaler.

    Removing an entry destroys it. Nothing is clicked into existence.
  EOT

  type = map(object({
    display_name = string

    # Pinned by digest, not just by tag. `:alpine` is a floating tag — the image
    # behind it changes without warning, so two applies months apart can produce
    # different infrastructure from identical code. The digest is what actually
    # makes this reproducible, and it is what Checkov's CKV_K8S_14/CKV_K8S_43
    # require. The tag is kept alongside it for human readability.
    # To roll forward: docker pull, then read the new digest from
    #   kubectl get pod -n tenant-<t> -o jsonpath='{..imageID}'
    image        = optional(string, "nginxinc/nginx-unprivileged:alpine@sha256:a718212f9cf21e241f14067333000a3f0930292f5354fe0db269e9a2a2596b9e")
    min_replicas = optional(number, 2)
    max_replicas = optional(number, 10)
    cpu_target   = optional(number, 50)
    tier         = optional(string, "standard")

    # Name of a ConfigMap in the tenant's namespace whose keys are served as the
    # site root (mounted read-only at /usr/share/nginx/html). The ConfigMap must
    # already exist — Terraform reads it, it does not create it, because on the
    # tenants migrated from the Django path the content is still Django-owned.
    # Null means the image's built-in default page.
    site_configmap = optional(string, null)
  }))

  validation {
    condition     = alltrue([for k, v in var.tenants : can(regex("^[a-z][a-z0-9]{1,20}$", k))])
    error_message = "Tenant keys must be lowercase alphanumeric, 2-21 chars, starting with a letter (Kubernetes namespace rules)."
  }

  validation {
    condition     = alltrue([for k, v in var.tenants : v.min_replicas >= 2])
    error_message = "min_replicas must be at least 2 — a single replica cannot survive a node drain or pod eviction."
  }

  validation {
    condition     = alltrue([for k, v in var.tenants : v.max_replicas >= v.min_replicas])
    error_message = "max_replicas must be greater than or equal to min_replicas."
  }
}

variable "isolation_only_tenants" {
  description = <<-EOT
    Tenants whose WORKLOAD was provisioned by the Django path (k8s_provisioner.py)
    but whose ISOLATION CONTROLS — NetworkPolicy and ResourceQuota — are managed
    here.

    This exists because of the dual-path problem: these namespaces, deployments,
    services and autoscalers already exist and are owned by Django. Adding such a
    tenant to var.tenants would make Terraform try to create all eight resources
    and collide with the live ones. This map codifies only the two controls that
    isolation depends on, and leaves the workload where it is.

    Every tenant here is a candidate to migrate into var.tenants later, once the
    workload itself is imported. See "Dual-path problem" in CLAUDE.md.
  EOT

  type = map(object({
    display_name = string
    max_replicas = optional(number, 10)
  }))

  default = {}

  validation {
    condition     = alltrue([for k, v in var.isolation_only_tenants : can(regex("^[a-z][a-z0-9]{1,20}$", k))])
    error_message = "Tenant keys must be lowercase alphanumeric, 2-21 chars, starting with a letter (Kubernetes namespace rules)."
  }

  validation {
    condition     = length(setintersection(keys(var.tenants), keys(var.isolation_only_tenants))) == 0
    error_message = "A tenant cannot be in both tenants and isolation_only_tenants — the two would fight over the same NetworkPolicy and ResourceQuota."
  }
}
