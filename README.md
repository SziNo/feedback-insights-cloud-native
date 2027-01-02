# Feedback Insights, cloud native

A company's customer feedback (reviews, complaints, survey answers) **tagged by an AI model** (sentiment, topics,
urgency, a one-line summary) and shown as trends on a dashboard, running on **Amazon EKS** the way a real service
runs: **deployed by GitOps** (Argo CD pulls from this repository; nothing outside the cluster can change it), the model
called through **Amazon Bedrock with no key anywhere** (EKS Pod Identity), a queue with a dead-letter queue between the
app and the model, a managed database, a CDN in front, secrets that never touch git, metrics, logs and alerts.

The cluster underneath comes from [eks-platform-template](https://github.com/SziNo/eks-platform-template). The
application was built by Claude Code in its own repository, [feedback-insights](https://github.com/SziNo/feedback-insights)
(the experiment: [docs/app-history.md](docs/app-history.md)); this repository puts it on the platform.

> **Status:** built and tested live (phase H, 2026-12-23): the walkthrough below ran on AWS, from an empty account to
> 4000 items tagged by the model, a load test, a node killed under traffic, and back to an empty account. The three
> problems the live test found are fixed (the notes, "Phase H"). The whole test cost 1.59 USD.

> **Two versions, until the next live test (2027-01-02):**
>
> | Version                                                                                                            | State                                  | What it is                                                                                                                    |
> | ------------------------------------------------------------------------------------------------------------------ | -------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
> | [`b319ffe`](https://github.com/SziNo/feedback-insights-cloud-native/tree/b319ffe2819e39c88afd462315a42a71279d8968) | **tested live (2026-12-23), it works** | built, used and torn down on AWS with the walkthrough below (after it only documents, comments and pinned CI actions changed) |
> | `main`                                                                                                             | **updated, not yet tested live**       | the same application on the platform of [eks-platform-template](https://github.com/SziNo/eks-platform-template) `844c1a9`     |
>
> `main` adds: a retry on outside outages, the order of the platform's charts, a smoke test that reaches an internal
> Gateway, a teardown that removes what EKS leaves behind, `leftovers.sh`, `ui.sh`, Argo CD's own alerts. It was checked
> offline and by the CI only. To build the tested version instead: `git switch -c tested b319ffe` before step 1. To take
> the update back on `main`: [docs/project-notes.md](docs/project-notes.md), "Brought up to the template", which also
> says what the next live test must show.

The deploy bot (the GitHub App that writes a new image tag into git for Argo CD) is explained in the template's guide
[docs/guides/ci-cd/05-the-deploy-bot.md](https://github.com/SziNo/eks-platform-template/blob/main/docs/guides/ci-cd/05-the-deploy-bot.md).

| Part          | Stack                                                                                                     |
| ------------- | --------------------------------------------------------------------------------------------------------- |
| Backend       | Python 3.14, FastAPI, SQLAlchemy 2, Alembic: the api, the worker, the Jobs ([README](apps/api/README.md)) |
| Frontend      | React, TypeScript (strict), Vite, Tailwind, TanStack Query ([README](apps/frontend/README.md))            |
| AI            | Amazon Bedrock, **Amazon Nova Lite** through the EU cross-region inference profile                        |
| Queue         | Amazon SQS + a dead-letter queue (5 receives)                                                             |
| Database      | Amazon RDS for MySQL 9.7, TLS required                                                                    |
| Delivery      | CloudFront (one HTTPS domain), S3 for the frontend, Envoy Gateway for the API, with a strict CSP          |
| Deployment    | **Argo CD (GitOps)**; the image on GHCR; a GitHub App writes the new tag into git through a pull request  |
| Secrets       | AWS Secrets Manager, fixed names, brought in by External Secrets (Pod Identity, read-only)                |
| Observability | Prometheus (a PodMonitor), Grafana (the dashboard ships with the app), Loki, four alert rules             |

## Architecture

```text
  browser ── HTTPS ──► CloudFront (one domain, a strict CSP on every answer)
                         ├── /api/* ──► VPC origin ──► internal NLB ──► Envoy Gateway ──► api pods (2-6, HPA)
                         │                                                                  │
                         └── default ─► S3: index.html + assets/ (private, OAC)             ▼
                                                                                RDS MySQL 9.7 (TLS)
                                                                                    ▲
  the worker:  new items ──► SQS ──► worker ──► Bedrock (Nova Lite, Pod Identity) ──┘
                              └─ 5 failed receives ──► DLQ ──► the worker's drain: the item "failed", an alert

  GitOps:      a merge in apps/api ──► CI builds ghcr.io/.../api:<sha> ──► the deploy bot's pull request (newTag)
               ──► the 7 checks ──► auto-merge ──► Argo CD (in the cluster) syncs:
               wave -2 secrets ──► wave -1 the migration (a Sync hook) ──► wave 0 the api and the worker
  Secrets:     Secrets Manager (feedback-insights/db, /app, /config) ──► External Secrets ──► Kubernetes Secrets
```

Nobody outside the cluster holds a right on it: the CI pushes an image and gets a commit into git, nothing more.

## Decisions

Every step with its reasons and the rejected alternatives: [docs/project-notes.md](docs/project-notes.md).

| Question                     | Chosen                                                                   | Instead of                                                                           |
| ---------------------------- | ------------------------------------------------------------------------ | ------------------------------------------------------------------------------------ |
| Deployment                   | **GitOps: Argo CD pulls**; the CI only writes a commit                   | a pipeline that pushes with `kubectl` (the helpdesk project)                         |
| The new tag into git         | a GitHub App's pull request, auto-merged when the checks are green       | `GITHUB_TOKEN` (its pull request runs no checks); a personal token; a ruleset bypass |
| The image registry           | GHCR                                                                     | ECR (its address holds the account id, and git is public)                            |
| The AI's credentials         | EKS Pod Identity on the worker's ServiceAccount; the api has no AWS role | an API key in a secret                                                               |
| The model call               | asynchronous, through SQS with a dead-letter queue                       | in the web request                                                                   |
| Account-specific values      | in Secrets Manager under fixed names (the queue URLs too)                | in the manifests (public)                                                            |
| The database password        | generated by Terraform, ephemeral, write-only                            | RDS's own secret (a random name: its ARN would be in git)                            |
| The migration                | an Argo CD Sync hook in wave -1, on every sync                           | a PreSync hook (no Secret yet on the first sync); at pod start                       |
| The dashboard and the alerts | in the app's folder, deployed with it                                    | Terraform writing them into the `monitoring` namespace                               |

## Repository structure

```text
apps/api/                     the backend: api, worker, migrations, the Jobs' commands (copied from the app's repository)
apps/frontend/                the React app
terraform/bootstrap|account|infra|platform   the template's roots (the platform)
terraform/app/                this project's AWS parts: RDS, SQS + DLQ, Bedrock rights, CloudFront + S3, secrets, External Secrets
k8s/apps/feedback-insights/   what Argo CD deploys: the api, the worker, the CronJobs, the migration hook,
                              the ExternalSecrets, the PodMonitor, the alert rules, the dashboard
k8s/jobs/create-admin/        a one-off Job, applied by hand
scripts/                      apply-all, teardown, cost-estimate, cost-guardian, github-setup, github-ci-secrets,
                              smoke-test, ui, leftovers
docs/                         the notes, the check questions, the app's history
```

## Run it on AWS, step by step

> Run end to end in the live test (phase H) and corrected where it was wrong: the times and the costs are the
> measured ones. Steps 0-4 and the cost guardian are the template's; its README has the longer version:
> [eks-platform-template, "Step by step"](https://github.com/SziNo/eks-platform-template#step-by-step-on-your-aws-account).

### 0. What you need

- An AWS account with an administrator identity (never the root user), a GitHub account, and **your own copy** of
  this repository (the CI, the deploy bot and Argo CD trust only your copy).
- Terraform 1.16, AWS CLI v2, kubectl 1.37, Helm 3, the GitHub CLI, jq, curl, git; Docker only for the app's tests.
- Bedrock access to Amazon Nova Lite in `eu-west-1` (no use-case form needed).
- **Cost** while it runs: **about 0.41 USD per hour** (`./scripts/cost-estimate.sh --app-nodes 1`), about 10 USD for a
  day forgotten. Tagging the 4000 sample rows: about 0.15 USD. Always finish with step 10.

### 1. Log in, your copy, your values

```bash
aws sts get-caller-identity && gh auth status
gh repo fork SziNo/feedback-insights-cloud-native --clone --default-branch-only && cd feedback-insights-cloud-native
gh api repos/<you>/feedback-insights-cloud-native --jq '"repo:\(.owner.login)@\(.owner.id)/\(.name)@\(.id)"'
for root in bootstrap account infra platform app; do
  cp terraform/$root/terraform.tfvars.example terraform/$root/terraform.tfvars
done
```

The `gh api` line prints your copy's OIDC subject: `github_oidc_subject_prefix` in `infra` **and** `app`. Every value is
explained in the `.example` files; this project's settings: `az_count = 2`, `single_nat_gateway = true`,
`ecr_repositories = []` (none: the image is on GHCR), the Gateway `scheme = "internal"`,
`enable_observability = true`, **`enable_gitops = true`** with `repo_url` = your copy and
`extra_denied_namespaces = ["external-secrets"]`. In `k8s/apps/feedback-insights` and `k8s/jobs/create-admin`, the
image name `ghcr.io/szino/...` becomes your own (lowercase).

### 2. Repository settings and the deploy bot (once)

```bash
./scripts/github-setup.sh
```

The ruleset with the **seven** required checks, the `production` environment, squash merges and auto-merge.
Then **the deploy bot**, a GitHub App (the CI's own token cannot open a pull request that runs the checks):
create it with the pre-filled link below (Contents and Pull requests: read and write, no webhook, only on your
account), install it **only on your copy**, generate a private key.

```text
https://github.com/settings/apps/new?name=<you>-deploy-bot&url=https://github.com/<you>/feedback-insights-cloud-native&webhook_active=false&public=false&contents=write&pull_requests=write
```

```bash
gh variable set DEPLOY_BOT_APP_ID --body "<the App ID>"         # from the App's page; not secret
gh variable set DEPLOY_BOT_CLIENT_ID --body "<the Client ID>"   # Iv...; not secret
gh secret set DEPLOY_BOT_PRIVATE_KEY < ~/Downloads/<you>-deploy-bot.*.private-key.pem && rm ~/Downloads/<you>-deploy-bot.*.private-key.pem
```

Then run `deploy-api` once (`gh workflow run deploy-api.yml`): it builds the first image and the bot's pull request
writes its tag into git. A new GHCR package takes the repository's visibility: check that the cluster can pull it
without logging in: `docker logout ghcr.io; docker manifest inspect ghcr.io/<you>/feedback-insights-cloud-native/api:<sha>`.

### 3. The cost guardian, then the build

```bash
./scripts/cost-guardian.sh apply      # then confirm the subscription in the e-mail from AWS
./scripts/cost-estimate.sh --app-nodes 1
time ./scripts/apply-all.sh           # 49m37s in the live test
```

`apply-all.sh` asks twice whether to connect GitHub: **no** the first time, **yes** the second (after the app root:
it then sets the frontend's values and `CI_AWS_ENABLED` in one go). It ends with a summary: the app's address
(`frontend_url`), the commands for the passwords.

### 4. The GitOps deploy: check it

```bash
kubectl -n argocd get applications.argoproj.io        # feedback-insights: Synced, Healthy
kubectl -n feedback-insights get externalsecrets,jobs,pods
```

Expected: the three ExternalSecrets `SecretSynced`, the `migrate` Job `Complete`, 2 `api` pods on two nodes, 1
`worker`, all `1/1`. The first sync waits for RDS: a failed one is tried again every 3 minutes, without a limit, and
`apply-all.sh` asks the ExternalSecrets to read their secrets again after the app root. To start a sync at once:
`kubectl -n argocd patch application feedback-insights --type merge -p '{"operation":{"sync":{}}}'`.

### 5. The first admin and the frontend

```bash
kubectl apply -k k8s/jobs/create-admin && kubectl -n feedback-insights logs job/create-admin   # "admin created"
gh workflow run deploy-frontend.yml   # approve it: Actions -> the run -> Review deployments -> production
aws secretsmanager get-secret-value --secret-id feedback-insights/app --query SecretString --output text | jq -r .ADMIN_PASSWORD
```

Open `frontend_url` (`terraform -chdir=terraform/app output -raw frontend_url`), sign in as `admin`. The browser's
console must show no CSP error (a `401` from `/api/auth/me` before the login is expected).

### 6. The AI: import, tag, watch

Admin → Imports → `apps/api/sample-data/feedback.csv`: check, then import (4000 new). The worker tags at once:

```bash
kubectl -n feedback-insights logs deploy/worker -f --tail=5   # "bedrock answered", "batch processed", done: 10
```

About 3.5 s per batch of 10: 4000 items in about 25-40 minutes, about 0.15 USD. Grafana shows it live:

```bash
terraform -chdir=terraform/platform output -raw grafana_admin_password; echo     # its own password (user admin)
kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80      # Dashboards -> Feedback Insights
```

### 7. The checks of the live test

| Check                | Command                                                                                                                             | Expected                                                                                                                                                                                      |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| the security headers | `curl -sSI "$URL/" \| grep -iE '^(content-security-policy\|cache-control)'`                                                         | the CSP; `no-cache` on `index.html`                                                                                                                                                           |
| the client IP        | `curl -s "$URL/api/auth/me" >/dev/null; kubectl -n feedback-insights logs -l app.kubernetes.io/name=api --since=1m \| grep auth/me` | `"ip"` = your public address, not `10.0.x.x`                                                                                                                                                  |
| the metrics          | `kubectl -n feedback-insights port-forward deploy/api 8082:8080 & curl -s localhost:8082/metrics \| grep ^http_requests_total`      | route templates (`/readyz`), no `unmatched`                                                                                                                                                   |
| a tag deploy         | a change in `apps/api`, merged                                                                                                      | a bot pull request, then Argo CD rolls over (it polls git every 3 minutes: `kubectl -n argocd annotate application feedback-insights argocd.argoproj.io/refresh=normal --overwrite` asks now) |

`curl -I` sends `HEAD`, which the API's routes answer with `405`: expected, the headers are there anyway.

### 8. Optional: load, a lost node, a refused model

What the live test did, with its numbers in the notes ("Phase H"): k6 with 50 users for 4 minutes (24 001 requests, 0
errors, the HPA 2 → 6); `aws ec2 terminate-instances` on the worker's node under traffic (150 of 150 answers,
Karpenter replaced it in 26-32 s); an explicit deny on the worker's role (`AccessDenied`, the worker not ready after 3
errors). Remove such a deny before the teardown: `aws iam delete-role-policy --role-name feedback-insights-worker
--policy-name <name>`.

### 9. Passwords

Each build makes new ones; none is in git or in your files:

| For          | Where                                                                                                  |
| ------------ | ------------------------------------------------------------------------------------------------------ |
| the app      | `aws secretsmanager get-secret-value --secret-id feedback-insights/app` → `ADMIN_PASSWORD`             |
| Grafana      | `terraform -chdir=terraform/platform output -raw grafana_admin_password`                               |
| Argo CD      | `kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' \| base64 -d` |
| the database | nobody needs it: Terraform generated it write-only                                                     |

### 10. Destroy everything

```bash
./scripts/teardown.sh                 # 19m52s in the live test
./scripts/cost-guardian.sh destroy
./scripts/leftovers.sh                # every kind of resource asked directly: none everywhere
```

The teardown switches the GitHub CI off, deletes Argo CD's applications first (otherwise they would recreate what is
deleted next), then the app root (RDS, CloudFront, the queues, the secrets), Karpenter's nodes, the Gateway, the
platform, the infra and the state bucket, and checks what could still cost money. "The tagging API still lists N
resources" right after it is normal. The live test's bill for the day: **1.59 USD** (Bedrock 0.13 of it; the notes, "H12").

## When something goes wrong

| Symptom                                                       | Cause, fix                                                                                                      |
| ------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| the Application `OutOfSync`, nothing past the ExternalSecrets | RDS is still building, or a secret got its value late: it is retried every 3 minutes; step 4's `patch` asks now |
| a merged tag, but the old pods still run                      | Argo CD polls git every 3 minutes (no webhook: the cluster is closed): wait, or the `refresh` annotation        |
| the Grafana login refused with the app's password             | two different passwords (step 9)                                                                                |
| a hand edit of a Secret is gone at once                       | External Secrets wrote the source's value back: change it in Terraform, then apply                              |
| the bot's pull request waits for ever                         | the App is not installed on the repository, or auto-merge is off (`github-setup.sh`)                            |
| a garbage line in a `terraform.tfvars` (`]633;E;...`)         | VS Code's shell integration got into an appended block: delete the line, append line by line                    |

## The application

The app's own README files: [apps/api](apps/api/README.md) (settings, endpoints, commands, tests) and
[apps/frontend](apps/frontend/README.md). Its history, and the two fixes made here: [docs/app-history.md](docs/app-history.md).

## The platform underneath

The cluster, Karpenter, the Gateway, observability, Argo CD, the CI and the scripts come from
[eks-platform-template](https://github.com/SziNo/eks-platform-template), where they are explained in one place. The
changes this project made to them, and what goes back to the template: the notes, "Phase H, To the template".

## How it was built

The app: by **Claude Code** from a brief, in its own repository ([the record](https://github.com/SziNo/feedback-insights/blob/main/docs/claude-code-log.md)).
The platform part: step by step with Claude in a chat, every Terraform file typed by hand, every phase a pull request
with its notes and check questions ([docs/](docs/README.md)).

## License

[MIT](LICENSE)
