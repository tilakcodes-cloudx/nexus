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
    image        = optional(string, "nginxinc/nginx-unprivileged:alpine")
    min_replicas = optional(number, 2)
    max_replicas = optional(number, 10)
    cpu_target   = optional(number, 50)
    tier         = optional(string, "standard")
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
