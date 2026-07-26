# ============================================================================
#  Outputs — what Terraform knows, the platform can display.
#  The NEXUS dashboard reads these to prove that what's on screen is what
#  Terraform declared. The UI is a window onto state, not the source of it.
# ============================================================================

output "tenant_count" {
  description = "Number of tenants currently declared as code."
  value       = length(var.tenants)
}

output "tenants" {
  description = "Full provisioned tenant inventory, derived from real Terraform state."
  value = {
    for k, v in var.tenants : k => {
      display_name = v.display_name
      namespace    = kubernetes_namespace.tenant[k].metadata[0].name
      service      = "${kubernetes_service.tenant_svc[k].metadata[0].name}.${kubernetes_namespace.tenant[k].metadata[0].name}.svc.cluster.local"
      deployment   = kubernetes_deployment.tenant_app[k].metadata[0].name
      autoscaler   = kubernetes_horizontal_pod_autoscaler_v2.tenant_hpa[k].metadata[0].name
      min_replicas = v.min_replicas
      max_replicas = v.max_replicas
      cpu_target   = "${v.cpu_target}%"
      tier         = v.tier
      managed_by   = "terraform"
    }
  }
}

output "verification_commands" {
  description = "Commands an examiner can run to independently verify this state is real."
  value = [
    "kubectl get ns -l app.kubernetes.io/managed-by=terraform",
    "kubectl get all -A -l app.kubernetes.io/managed-by=terraform",
    "kubectl get networkpolicy -A",
    "kubectl get resourcequota -A",
    "terraform state list",
  ]
}
