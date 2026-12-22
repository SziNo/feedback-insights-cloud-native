# ==========================================================================================
# The app's secrets in AWS Secrets Manager, under FIXED names: the ExternalSecrets in git (Argo CD)
# refer to them by name, so git holds no ARN and no account id. Terraform generates the values but
# NEVER keeps them: an ephemeral value goes through a write-only argument, so it is in no plan and no state.
#
#   feedback-insights/db      DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD   the api, the worker, the Jobs
#   feedback-insights/app     ADMIN_PASSWORD                                    only the create-admin Job
#   feedback-insights/config  AWS_REGION, SQS_*, BEDROCK_MODEL_ID               the worker (and the api's estimate)
# ==========================================================================================

# The database password: generated in the apply, forgotten right after it ("ephemeral").
# Letters and digits only: nothing to escape anywhere (the URL, a shell, the RDS rules on / @ " and spaces).
ephemeral "random_password" "db" {
  length  = 40    # about 238 bits: far beyond guessing
  special = false # letters and digits only
}

# The first admin's password, for the create-admin Job (phase E). The app's rule: 12-128 characters.
ephemeral "random_password" "admin" {
  length  = 32    # well inside the app's 12-128
  special = false # letters and digits only
}

# ---------- feedback-insights/db ----------
resource "aws_secretsmanager_secret" "db" {
  name        = "${var.project_name}/db"                           # the fixed name the ExternalSecret uses
  description = "How the app connects to its database (RDS MySQL)" # shown in the console

  # A lab: deleted at once on destroy. The default 30-day recovery window would keep the name taken,
  # and the next build would fail ("a secret with this name is already scheduled for deletion").
  recovery_window_in_days = 0
}

# One JSON: External Secrets maps every key to an environment variable of the same name (phase E).
resource "aws_secretsmanager_secret_version" "db" {
  secret_id = aws_secretsmanager_secret.db.id # the secret above

  # Write-only (_wo): sent to AWS, saved nowhere. The non-secret parts come from the database itself.
  secret_string_wo = jsonencode({
    DB_HOST     = aws_db_instance.this.address        # the database's private DNS name
    DB_PORT     = tostring(aws_db_instance.this.port) # 3306, as text: environment variables are text
    DB_NAME     = aws_db_instance.this.db_name        # feedback
    DB_USER     = aws_db_instance.this.username       # feedback
    DB_PASSWORD = ephemeral.random_password.db.result # the SAME value as password_wo in database.tf
  })
  secret_string_wo_version = var.db_password_version # written only when this number changes (or on create)

  lifecycle {
    # Terraform cannot see a write-only value drift. If the database is rebuilt, it gets the password of
    # THAT apply: this version is rebuilt with it in the same apply, so the two can never differ.
    replace_triggered_by = [aws_db_instance.this.id]
  }
}

# ---------- feedback-insights/app ----------
resource "aws_secretsmanager_secret" "app" {
  name                    = "${var.project_name}/app"                           # the fixed name the ExternalSecret uses
  description             = "The app's own secrets: the first admin's password" # shown in the console
  recovery_window_in_days = 0                                                   # deleted at once on destroy (as above)
}

resource "aws_secretsmanager_secret_version" "app" {
  secret_id = aws_secretsmanager_secret.app.id # the secret above

  secret_string_wo = jsonencode({
    ADMIN_PASSWORD = ephemeral.random_password.admin.result # read by the create-admin Job only (phase E)
  })
  secret_string_wo_version = var.app_secret_version # new values: raise it by one in the tfvars and apply
}


# ---------- feedback-insights/config ----------
# Not secret, but made here and specific to this account: the queues' URLs hold the account id, and git (a
# public repository, read by Argo CD) must not. External Secrets brings them into the pods like the secrets.
# The queue settings and the model are here too, from the same tfvars values the queue and the worker's role
# were made with: the worker checks SQS_MAX_RECEIVES against the queue at start, so they cannot drift apart.
resource "aws_secretsmanager_secret" "config" {
  name                    = "${var.project_name}/config"                                # the fixed name the ExternalSecret uses
  description             = "The app's settings from Terraform (queue URLs, the model)" # shown in the console
  recovery_window_in_days = 0                                                           # deleted at once on destroy (as above)
}

resource "aws_secretsmanager_secret_version" "config" {
  secret_id = aws_secretsmanager_secret.config.id # the secret above

  # A normal (not write-only) value: nothing secret, so it may be in the state, and Terraform updates it
  # whenever one of the values changes.
  secret_string = jsonencode({
    AWS_REGION             = var.region                             # boto3's region
    SQS_QUEUE_URL          = aws_sqs_queue.main.url                 # queue.tf
    SQS_DLQ_URL            = aws_sqs_queue.dlq.url                  # queue.tf
    SQS_VISIBILITY_SECONDS = tostring(var.queue_visibility_seconds) # the same value as the queue's
    SQS_MAX_RECEIVES       = tostring(var.queue_max_receives)       # the same value as the redrive policy's
    BEDROCK_MODEL_ID       = var.bedrock_inference_profile_id       # the same profile the worker's role allows
  })
}
