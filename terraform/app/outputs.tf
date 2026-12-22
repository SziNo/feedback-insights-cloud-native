# What the root made: the first check after an apply (terraform -chdir=terraform/app output).
# No secret here: the secrets' NAMES only, the values stay in Secrets Manager.

# ---------- The database ----------
output "db_host" {
  description = "The database's DNS name (it is also in the secret feedback-insights/db). Private: resolves only inside the VPC."
  value       = aws_db_instance.this.address
}

# ---------- The queue: the worker's SQS_QUEUE_URL and SQS_DLQ_URL (phase E) ----------
output "queue_url" {
  description = "The main queue's URL."
  value       = aws_sqs_queue.main.url
}

output "dlq_url" {
  description = "The dead-letter queue's URL."
  value       = aws_sqs_queue.dlq.url
}

# ---------- The secrets: their names (External Secrets and the admin use them) ----------
output "db_secret_name" {
  description = "The database secret (DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD)."
  value       = aws_secretsmanager_secret.db.name
}

output "config_secret_name" {
  description = "The app's settings from Terraform (AWS_REGION, SQS_*, BEDROCK_MODEL_ID)."
  value       = aws_secretsmanager_secret.config.name
}

output "app_secret_name" {
  description = "The app's secret: aws secretsmanager get-secret-value --secret-id <this> shows the first admin's password."
  value       = aws_secretsmanager_secret.app.name
}

# ---------- The frontend: what the deploy workflow needs (phase F) ----------
output "frontend_url" {
  description = "The app's address: CloudFront's own domain."
  value       = "https://${aws_cloudfront_distribution.frontend.domain_name}"
}

output "frontend_bucket_name" {
  description = "The bucket the deploy uploads the built frontend to."
  value       = aws_s3_bucket.frontend.bucket
}

output "cloudfront_distribution_id" {
  description = "The distribution: the deploy invalidates index.html here after an upload."
  value       = aws_cloudfront_distribution.frontend.id
}

# ---------- The roles ----------
output "github_frontend_role_arn" {
  description = "GitHub Actions assumes this role to upload the frontend (phase F)."
  value       = aws_iam_role.github_frontend.arn
}

output "worker_role_arn" {
  description = "The worker's Pod Identity role (SQS + Bedrock): for checking in the IAM console."
  value       = module.worker_role.role_arn
}

output "external_secrets_role_arn" {
  description = "External Secrets' Pod Identity role (reads the three secrets)."
  value       = module.external_secrets_role.role_arn
}
