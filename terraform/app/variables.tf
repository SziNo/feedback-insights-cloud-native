# No defaults on purpose: every value comes from terraform.tfvars (like the other roots).

variable "project_name" {
  description = "Short project name (the same as in terraform/infra/)."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,18}[a-z0-9]$", var.project_name)) # the same rule as in infra
    error_message = "project_name must be 3-20 chars: lowercase letters, digits and hyphens, starting with a letter."
  }
}

variable "owner" {
  description = "A short handle (not an e-mail): the Owner tag on every resource."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,31}$", var.owner)) # no @: an e-mail address cannot slip in
    error_message = "owner must be 2-32 chars: lowercase letters, digits and hyphens, starting with a letter."
  }
}

variable "region" {
  description = "AWS region (the same as in terraform/infra/)."
  type        = string

  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]$", var.region)) # e.g. eu-west-1
    error_message = "region must look like an AWS region, e.g. eu-west-1."
  }
}

variable "cluster_name" {
  description = "Name of the EKS cluster created by terraform/infra/ (infra: terraform output -raw cluster_name)."
  type        = string
}

# ---------- The database (RDS MySQL) ----------
variable "db_instance_class" {
  description = "RDS instance class, e.g. db.t4g.micro (2 vCPU burstable, 1 GiB: enough for a lab)."
  type        = string
}

variable "db_engine_version" {
  description = "MySQL major.minor, e.g. \"9.7\": RDS picks the newest patch and updates it in the maintenance window."
  type        = string

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+$", var.db_engine_version)) # 9.7, not 9 and not 9.7.4
    error_message = "db_engine_version must be major.minor, e.g. \"9.7\" (the patch is updated automatically)."
  }
}

variable "db_allocated_storage_gb" {
  description = "The database's disk in GB (gp3). 20 is the minimum of RDS gp3."
  type        = number

  validation {
    condition     = var.db_allocated_storage_gb >= 20 && var.db_allocated_storage_gb <= 100 # a lab: more only costs money
    error_message = "db_allocated_storage_gb must be 20-100 (a lab: more only costs money)."
  }
}

# ---------- The queue (SQS) ----------
# Both values also go into the worker's environment (phase E): the worker checks them at start.
variable "queue_visibility_seconds" {
  description = "How long a received message stays hidden (the worker's SQS_VISIBILITY_SECONDS)."
  type        = number

  validation {
    condition     = var.queue_visibility_seconds >= 10 && var.queue_visibility_seconds <= 43200 # the app's and SQS's limits (12 h)
    error_message = "queue_visibility_seconds must be 10-43200."
  }
}

variable "queue_max_receives" {
  description = "Deliveries before a message goes to the DLQ (the worker's SQS_MAX_RECEIVES: must be equal)."
  type        = number

  validation {
    condition     = var.queue_max_receives >= 1 && var.queue_max_receives <= 1000 # the limits of SQS
    error_message = "queue_max_receives must be 1-1000."
  }
}

# ---------- The AI model (Bedrock) ----------
variable "bedrock_inference_profile_id" {
  description = "The Bedrock inference profile the worker calls (the worker's BEDROCK_MODEL_ID), e.g. eu.amazon.nova-lite-v1:0."
  type        = string

  validation {
    condition     = can(regex("^(eu|us|apac|global)\\.[a-z0-9.-]+:[0-9]+$", var.bedrock_inference_profile_id)) # a cross-region profile, not a bare model id
    error_message = "bedrock_inference_profile_id must be a cross-region inference profile id, e.g. eu.amazon.nova-lite-v1:0."
  }
}

# ---------- The secrets (secrets.tf) ----------
variable "db_password_version" {
  description = "Version of the database password: raise it by one to generate a new one (RDS and the secret together)."
  type        = number

  validation {
    condition     = var.db_password_version >= 1 && floor(var.db_password_version) == var.db_password_version # a whole number
    error_message = "db_password_version must be a whole number, 1 or more."
  }
}

variable "app_secret_version" {
  description = "Version of the app's secret values (the admin password): raise it by one to generate new ones."
  type        = number

  validation {
    condition     = var.app_secret_version >= 1 && floor(var.app_secret_version) == var.app_secret_version # a whole number
    error_message = "app_secret_version must be a whole number, 1 or more."
  }
}

# ---------- GitHub Actions (the frontend deploy role) ----------
variable "github_oidc_subject_prefix" {
  description = "The start of the `sub` claim of this repository's GitHub tokens: the same as in terraform/infra/."
  type        = string
}

variable "github_environment" {
  description = "The GitHub environment of the deploy jobs: the same as in terraform/infra/ (production)."
  type        = string
}

# ---------- External Secrets ----------
variable "external_secrets_chart_version" {
  description = "Version of the external-secrets Helm chart (charts.external-secrets.io), e.g. 1.2.0."
  type        = string

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.external_secrets_chart_version)) # an exact version
    error_message = "external_secrets_chart_version must be an exact version like 1.2.0 (no range, no v)."
  }
}
