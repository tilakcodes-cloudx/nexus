terraform {
  required_version = ">= 1.5.0"

  required_providers {
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.30"
    }
  }

  # State lives on disk for this single-node platform.
  # In a multi-engineer team this would be a remote backend
  # (S3 + DynamoDB lock, or Terraform Cloud) so state is shared and locked.
  backend "local" {
    path = "nexus.tfstate"
  }
}

provider "kubernetes" {
  config_path = var.kubeconfig_path
}
