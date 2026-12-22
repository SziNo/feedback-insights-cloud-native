terraform {
  required_version = "~> 1.16" # the same Terraform version as the other roots

  required_providers {
    aws = {
      source  = "hashicorp/aws" # RDS, SQS, S3, CloudFront, IAM, Secrets Manager
      version = "~> 6.0"        # the same major version as the other roots
    }
    random = {
      source  = "hashicorp/random" # the app's generated secrets (secrets.tf)
      version = "~> 3.7"           # 3.7+: ephemeral random_password, never written to the state
    }
    kubernetes = {
      source  = "hashicorp/kubernetes" # cluster objects that are not the app's (the Grafana dashboard, phase G)
      version = "~> 3.0"               # the same major version as terraform/platform
    }
    helm = {
      source  = "hashicorp/helm" # the External Secrets operator: cluster-wide, so Terraform, not Argo CD
      version = "~> 3.0"         # the same major version as terraform/platform
    }
  }

  # Partial configuration, like infra and platform: the bucket comes from backend.hcl.
  backend "s3" {
    key          = "app/terraform.tfstate" # the same bucket, its own key: destroyed and rebuilt on its own
    use_lockfile = true                    # a lock file next to the state in S3: no two applies at once
    encrypt      = true                    # the state is encrypted at rest
  }
}
