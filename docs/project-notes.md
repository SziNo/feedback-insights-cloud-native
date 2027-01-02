# Project notes: feedback-insights-cloud-native

The Feedback Insights application on the EKS platform: every step in order, each decision with its rejected
alternatives, how it works, and what came out. Every phase ends with "### The code, with its comments": the files it
added, whole.

The platform's own decisions are in the template's
[notes.md](https://github.com/SziNo/eks-platform-template/blob/main/docs/notes.md); the application's are in
[feedback-insights](https://github.com/SziNo/feedback-insights/blob/main/docs/project-notes.md). This file is about
putting the two together.

---

## Phase 0: the repository

### What was done

- The repository `SziNo/feedback-insights-cloud-native` was created from the template (`gh repo create --template`),
  public, and cloned into `~/codecool/FutureProjects/`.
- Commits use the GitHub noreply address, set for this repository only (`git config user.email`), so no private
  address appears in the public history.
- **The template's learning material was removed from `docs/`** in the first pull request: the guides, `notes.md`,
  `eks-jogosultsagok.md`. `docs/README.md` became an index of this project's documents, with links to the template's
  material and to the application's repository.

### Why the learning material is not copied

| Option                                                    | Chosen? | Why                                                                                                    |
| --------------------------------------------------------- | ------- | ------------------------------------------------------------------------------------------------------ |
| **link the template's `docs/`, keep only this project's** | **yes** | the platform's material keeps changing; one copy is kept up to date, two copies drift apart            |
| keep the copy that came with the template                 | no      | the helpdesk project did this first and removed it at the end (its phase H): the same work, only later |

**A trap for later:** `git merge template/main` (the template's way of bringing its updates into a project) brings
the removed files back. After such a merge, run `git rm -r docs/guides docs/notes.md docs/eks-jogosultsagok.md` again
before the commit, or bring changes in with `git cherry-pick` instead.

### What this project starts from

- **The application:** [feedback-insights](https://github.com/SziNo/feedback-insights), built by Claude Code (an
  experiment), with its own CI. Its notes end with a "Before the platform" list: the questions this project answers
  (IAM of the worker, the SQS redrive policy, the real client IP, the upload size through CloudFront, the CSP,
  Dependabot, the Bedrock model, the Kubernetes Jobs, the probes).
- **The platform:** the template as it is on the day of the copy, with the lessons of the first project
  ([helpdesk-cloud-native](https://github.com/SziNo/helpdesk-cloud-native)) already in it.
- **The rule of the split:** the application repository is only the app; everything DevOps (the cloud, the IAM, the
  secrets, the deploy, the CDN, the security headers, Dependabot) is built here, by hand, in a chat.

## The plan of the phases

The same shape as the helpdesk project, with two new parts: **GitOps** (Argo CD deploys the app) and the app's own
**AWS calls** (SQS and Bedrock, through Pod Identity). The input is the app's
["Before the platform"](https://github.com/SziNo/feedback-insights/blob/main/docs/project-notes.md) list.

| Phase | What                                                                                                                                                         | Written by         |
| ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------ |
| A     | the app copied into `apps/`, its CI, the required checks, the app history                                                                                    | files (ZIP)        |
| B     | `github-setup.sh` (ruleset, `production` environment), the platform's tfvars (observability on, GitOps on, internal Gateway), the cost estimate              | Szino + files      |
| C     | `terraform/app`: RDS MySQL 9.7, S3 + CloudFront + VPC origin with a CSP, SQS + DLQ, the worker's Pod Identity role (SQS, Bedrock), the frontend role         | **Szino, by hand** |
| D     | External Secrets (the app's secrets, the RDS password), the namespace                                                                                        | Szino + files      |
| E     | manifests: `api` (Deployment, HPA, PDB, Service, HTTPRoute), `worker`, CronJobs (`digest`, `cleanup`), `migrate` as an Argo CD PreSync hook, ServiceMonitors | files (ZIP)        |
| F     | the deploy: image → ECR → the commit SHA into the manifests → Argo CD syncs; the frontend to S3; Dependabot for pip and npm                                  | files (ZIP)        |
| G     | the Grafana dashboard from the app's metrics and logs; an alert on the dead-letter metric                                                                    | files (ZIP)        |
| H     | the live test: real AI tags, a load test (HPA + Karpenter), the real client IP, a 10 MiB upload, a spot interruption, teardown, the bill                     | together           |
| I     | the wrap-up; the project linked in the template's README                                                                                                     | files (ZIP)        |

**Decided at the start of their phase:** who creates the namespace with GitOps on (D); how a new image's SHA gets
into git when `main` only takes pull requests (F, the central question of GitOps here); `create-admin` and the sample
import as one-off Jobs, and how the sample data gets into the cluster when it is not in the image (E, H).

**Already checked:** Amazon RDS offers MySQL 9.7 on `db.t4g.micro` in `eu-west-1` (on 2026-12-21: `9.7.4`), the same
major version as the app's tests:

```bash
aws rds describe-orderable-db-instance-options --region eu-west-1 \
  --engine mysql --db-instance-class db.t4g.micro \
  --query 'OrderableDBInstanceOptions[?starts_with(EngineVersion, `9.`)].EngineVersion' --output text | tr '\t' '\n' | sort -uV
# 9.7.4
```

---

## Phase A: the app in `apps/`

### What was done

- **The app copied** from [feedback-insights](https://github.com/SziNo/feedback-insights) at commit `8e22809` (its
  phase A9, the last one): `apps/api/` (backend, worker, migrations, tests, the sample data) and `apps/frontend/`.
  The template's placeholder `apps/.gitkeep` went away.
- **The app's CI** as `.github/workflows/app-ci.yml`: three jobs, `app-backend` (against a real MySQL 9.7 and
  ElasticMQ), `app-frontend` (lint, types, tests, build, the OpenAPI type drift) and `app-image` (build and the smoke
  test: read-only, UID 10001, JSON logs, graceful shutdown).
- **One fix in the app:** the smoke test read its ElasticMQ config from `../../../compose/`, the app repository's
  root, which is not copied. The first `app-image` run failed in 15 seconds with
  `cd: scripts/../../../compose: No such file or directory`. The config moved next to the script.
- **The required checks:** `scripts/github-setup.sh` lists the three new jobs next to the platform's four; the
  ruleset is applied in phase B.
- **`.gitattributes`** from the app: the sample CSV files are compared byte for byte with a fresh generator run, and
  `broken.csv` holds invalid UTF-8 on purpose, so git must never normalise them.
- **`.gitignore`** gained the app's ignores that the template did not have (`.venv/`, `.mypy_cache/`, dumps).
- **`docs/app-history.md`**: where the app came from (the Claude Code experiment) and what changed on the way.
- **The README** got a banner: what this repository is, until it is rewritten in phase I.

### Decisions

| Decision                             | Chosen                                                           | Rejected, and why                                                                                                            |
| ------------------------------------ | ---------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| How to copy                          | `git archive` of the app's `main`, only tracked files            | `cp -r` (would bring `node_modules/`, `.venv/`, caches); a git submodule (two repositories to keep in step for every change) |
| The app's history                    | not carried over; `docs/app-history.md` links the app repository | `git subtree` with the history (hundreds of commits of another project in this one's log)                                    |
| The CI jobs' names                   | `app-backend`, `app-frontend`, `app-image`                       | the app's `backend` / `frontend` / `image` (too generic next to the platform's jobs)                                         |
| The app's `lint` job                 | left out                                                         | kept (actionlint and zizmor would run twice: `workflow-lint` in terraform-pr.yml does it)                                    |
| A paths filter on app-ci             | none                                                             | `paths: apps/**` (a required check that does not run leaves a pull request waiting for ever)                                 |
| Local development (`docker compose`) | stays in the app repository                                      | copied too (this repository is the cloud; two compose files would drift)                                                     |

### How to check it

```bash
git -C ../feedback-insights rev-parse --short HEAD   # 8e22809: the commit that was copied
diff -r <(cd ../feedback-insights && git ls-files apps | sort) <(git ls-files apps | sort) && echo "same files"
gh pr checks --watch                                  # 7 checks: the platform's 4 and app-backend, app-frontend, app-image
```

### The code, with its comments

`.github/workflows/app-ci.yml` (the header; the jobs are the app repository's, renamed)

```yaml
# The application's checks: the backend (against a real MySQL 9.7 and ElasticMQ), the frontend
# and the container image. Copied from the app's own repository (SziNo/feedback-insights,
# .github/workflows/ci.yml) with the jobs renamed app-*, so they cannot be mistaken for the
# platform's jobs (terraform-pr.yml). The job names are required checks of the main ruleset
# (scripts/github-setup.sh, REQUIRED_CHECKS): renaming one means updating that list too.
# Its lint job is left out: terraform-pr.yml's workflow-lint already runs actionlint and zizmor.
name: app-ci

on:
  pull_request:
  push:
    branches: [main]
# No paths filter on purpose: a required check that does not run leaves a pull request
# waiting for ever. The jobs take about two minutes.

# No permissions by default; each job asks only for what it needs.
permissions: {}
```

`scripts/github-setup.sh` (the changed line)

```bash
REQUIRED_CHECKS=(terraform-checks helm-charts workflow-lint terraform-plan app-backend app-frontend app-image) # job names in terraform-pr.yml and app-ci.yml
```

`.gitattributes`

```text
# The sample CSV files are compared byte for byte with a fresh generator run, and
# broken.csv holds invalid UTF-8 on purpose: git must never touch their line ends
# or treat them as text to normalise.
apps/api/sample-data/*.csv -text diff
```

`apps/api/scripts/smoke-test.sh` (the changed lines)

```bash
# The queues (and the redrive policy) the worker checks at start; next to this script.
ELASTICMQ_CONF="$(cd "$(dirname "$0")" && pwd)/elasticmq.conf"
```

`apps/api/scripts/elasticmq.conf` (the new header; the rest is the app repository's `compose/elasticmq.conf`)

```text
# ElasticMQ for the image smoke test (smoke-test.sh, next to this file): the two
# queues Terraform creates on AWS. Moved here from the app repository's compose/
# folder, which this repository does not have (local development stays there).
include classpath("application.conf")

# The host and port in the queue URLs ElasticMQ hands out; they match the worker's
# SQS_QUEUE_URL. The worker itself connects through AWS_ENDPOINT_URL_SQS.
node-address {
  protocol = http
  host = elasticmq
  port = 9324
  context-path = ""
}
```

The first CI run: 5 green, `terraform-plan` skipped (no AWS yet), `app-image` red because of the path above; green after
the fix.

---

## Phase B: GitHub settings, the tfvars, the cost

### What was done

- **The four tfvars** (`bootstrap`, `account`, `infra`, `platform`) were copied from the helpdesk project and changed
  with `sed`. They are local files only: `.gitignore` keeps every `*.tfvars` out of git (`git check-ignore` confirmed
  it). What they hold is below with example values.
- **`scripts/github-setup.sh`** was run once: secret scanning with push protection, Dependabot alerts, a read-only
  `GITHUB_TOKEN`, approval for fork pull requests, the `protect-main` ruleset with the **7 required checks**, the
  `production` environment (Szino as the required reviewer, no admin bypass, only `main` may deploy) and the
  repository variables `AWS_REGION` and `PROJECT_NAME`.
- **The cost** was estimated before anything was built (`scripts/cost-estimate.sh`).

### Decisions

| Setting                       | Chosen                                     | Rejected, and why                                                                                                                       |
| ----------------------------- | ------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------- |
| `project_name`                | `feedback-insights` (17 of the allowed 20) | a short code like `fi` (the prefix of every resource name: unreadable in the console and on the bill)                                   |
| `az_count`, NAT               | 2 zones, 1 shared NAT gateway              | 3 zones with a NAT each (production; about 0.1 USD/h more for a test that runs a few hours)                                             |
| `ecr_repositories`            | `["api"]` only                             | `backend` + `frontend` as in the template: one image runs the api, the worker and every Job; the frontend is static files on S3         |
| `ecr_force_delete`            | `true`                                     | `false` (production: images are never lost by accident; here the teardown must leave nothing behind)                                    |
| Gateway `scheme`              | `internal`                                 | `internet-facing` (a public NLB; CloudFront reaches the internal one through a VPC origin, as in the helpdesk project)                  |
| `enable_observability`        | `true`                                     | off (phase G builds the dashboard and the dead-letter alert on it)                                                                      |
| `enable_gitops`               | **`true`**                                 | off, as in the helpdesk project (the new part of this project: Argo CD deploys the app from git)                                        |
| `create_github_oidc_provider` | `false`                                    | `true` (only one GitHub OIDC provider per account, and one already exists: it is looked up, not created)                                |
| `enable_cost_ai_summary`      | `false`                                    | `true` (the Haiku model needs the Anthropic use case form, not filled on this student account; whether it ever worked is checked later) |

**The GitHub OIDC provider already exists.** `aws iam list-open-id-connect-providers` found one, and its ARN ends with
`token.actions.githubusercontent.com`. It is most likely left over from an earlier helpdesk apply that the teardown did
not delete. It costs nothing (IAM is free), but "nothing stays up" should hold for it too: to be checked in the
template's `teardown.sh` (on purpose or a gap?).

**The `sub` claim is immutable.** GitHub writes `repo:<owner>@<owner_id>/<repo>@<repo_id>` into the OIDC token of
this repository (both commands below gave the same). The ids do not change when the repository is renamed, so a new
repository with the same name cannot take over the CI roles.

### The cost

`./scripts/cost-estimate.sh --app-nodes 1` (the platform from the tfvars, plus one spot node for the app):

| Part                                               | USD/h     |
| -------------------------------------------------- | --------- |
| EKS control plane                                  | 0.100     |
| system nodes: 2 × t3.medium + disks                | 0.097     |
| Gateway: internal NLB (no public IPv4)             | 0.025     |
| NAT gateway: 1 (+ its public IPv4)                 | 0.053     |
| Karpenter: 2 spot nodes for observability + GitOps | 0.074     |
| observability volumes: 20 GB gp3                   | 0.002     |
| the app: 1 spot node                               | 0.037     |
| **the platform, while it runs**                    | **0.388** |
| once per build: images through the NAT (4-9 GB)    | 0.19-0.43 |

The script does not count the app's own AWS services (phase C). An estimate from the list prices, to be checked on
the bill in phase H:

| Part                                       | Cost                                                                     |
| ------------------------------------------ | ------------------------------------------------------------------------ |
| RDS MySQL `db.t4g.micro`, one zone, 20 GB  | about 0.02 USD/h                                                         |
| SQS, CloudFront, S3, ECR                   | about 0 at this traffic (free tiers, cents)                              |
| Secrets Manager                            | 0.40 USD per secret per month, by the hour: under 0.001 USD/h            |
| Bedrock (Nova Lite), tagging the 4000 rows | about 0.42 USD once (the 500-row test cost 0.052 USD in the app project) |

**All together: about 0.41 USD/h**, 9.8 USD if it were left running for a day. A live-test day of about six hours
with one build and all rows tagged: **about 3 USD**. Left running is what costs; the teardown at the end of every
session is the rule, as in the helpdesk project.

### How to check it

```bash
git check-ignore -v terraform/infra/terraform.tfvars          # the tfvars are ignored
gh api repos/SziNo/feedback-insights-cloud-native/actions/oidc/customization/sub --jq '.sub_claim_prefix'
gh api repos/SziNo/feedback-insights-cloud-native/rulesets --jq '.[].id' \
  | xargs -I{} gh api repos/SziNo/feedback-insights-cloud-native/rulesets/{} \
      --jq '.rules[] | select(.type=="required_status_checks") | .parameters.required_status_checks[].context'
gh variable list                                               # AWS_REGION, PROJECT_NAME
aws iam list-open-id-connect-providers --query 'OpenIDConnectProviderList[].Arn' --output text \
  | grep -o 'token.actions.githubusercontent.com'              # the host only, not the account id
```

### The code, with its comments

No code changed in this phase. The tfvars are not in git; the lines that differ from the helpdesk project, with
example values in place of the real ones:

`terraform/infra/terraform.tfvars`

```hcl
project_name = "feedback-insights"                  # the prefix of every resource name (3-20 characters)
az_count           = 2                              # two zones: enough for a test, the RDS subnet group needs two
single_nat_gateway = true                           # one shared NAT gateway (cheaper, for dev)
public_access_cidrs = ["203.0.113.10/32"]           # only this IP reaches the EKS API (yours: curl -s https://checkip.amazonaws.com)
ecr_repositories = ["api"]                          # one image for the api, the worker and the Jobs
ecr_force_delete = true                             # the teardown deletes the repository with its images
github_oidc_subject_prefix  = "repo:my-org@123456/my-repo@987654321" # this repository's immutable sub claim
create_github_oidc_provider = false                 # one already exists in the account: looked up
state_bucket_name = "feedback-insights-tfstate-123456789012-eu-west-1"
```

`terraform/platform/terraform.tfvars`

```hcl
cluster_name  = "feedback-insights-eks"
gateway = {
  # name: as in the helpdesk project
  scheme = "internal" # the NLB gets no public address: CloudFront reaches it through a VPC origin
}
enable_observability = true # Prometheus, Grafana, Loki: phase G builds on them
enable_gitops        = true # Argo CD
gitops = {
  argo_cd_chart_version = "10.20.12"
  repo_url              = "https://github.com/SziNo/feedback-insights-cloud-native.git" # this repository, public
  revision              = "main"     # the branch Argo CD follows
  path                  = "k8s/apps" # one Application manifest per app in here
}
```

`terraform/account/terraform.tfvars`

```hcl
enable_cost_ai_summary = false # the cost guardian's AI summary: off (see the decisions above)
```

---

## Phase C: the app's AWS parts (`terraform/app`)

### What was done

A fifth Terraform root, `terraform/app`: what the app needs from AWS beyond the platform. Szino typed the new files;
the ones that are the helpdesk project's with small changes were copied and edited, and the later edits came as files.

| File                  | What                                                                                           | New compared with the helpdesk project                                                      |
| --------------------- | ---------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| `versions.tf`         | Terraform and the four providers; the state in S3 under `app/terraform.tfstate`                | the same                                                                                    |
| `providers.tf`        | AWS with default tags (`Component = app`); Kubernetes and Helm log in with `aws eks get-token` | the same (copied)                                                                           |
| `cluster.tf`          | the VPC, the private subnets and the nodes' security group, read from the cluster by name      | port 3306 in the comment                                                                    |
| `database.tf`         | RDS **MySQL 9.7**, private, TLS required, password write-only                                  | MySQL instead of PostgreSQL; own parameter group; the password from Terraform, not from RDS |
| `queue.tf`            | **SQS** main queue + dead-letter queue, redrive after 5 receives                               | **new**: the helpdesk app had no queue                                                      |
| `worker-iam.tf`       | the **worker's Pod Identity role**: SQS and `bedrock:InvokeModel`                              | **new**: the AI part                                                                        |
| `frontend.tf`         | S3 + CloudFront (OAC, SPA routing), **our own response headers policy with a CSP**             | the CSP instead of AWS's managed security headers                                           |
| `api.tf`              | `/api/*` to the internal NLB through a CloudFront VPC origin                                   | the same (one comment)                                                                      |
| `secrets.tf`          | `feedback-insights/db` and `feedback-insights/app` in Secrets Manager, fixed names             | fixed names, the DB password in it too                                                      |
| `iam.tf`              | GitHub's frontend-upload role; External Secrets' role                                          | **no backend deploy role, no CodeBuild** (GitOps)                                           |
| `external-secrets.tf` | the operator + a `ClusterSecretStore` (own small chart)                                        | the ExternalSecrets are **not** here: they go into git (phase E)                            |
| `outputs.tf`          | the queues' URLs, the secrets' names, the frontend's and the roles' values                     | the queue URLs                                                                              |

`terraform-pr.yml` validates the new root too (`for root in bootstrap infra platform account app`).

Nothing was applied: the root reads the cluster and the Gateway's NLB, so it can be planned only with the platform up.
The first apply is the short live try after phase D.

### What GitOps changed

**The helpdesk project's deploy part is gone.** There, `deploy.tf` (257 lines) held a CodeBuild project inside the VPC
that ran `kubectl`, a `github_deploy` role, an EKS access entry for CodeBuild and a `deployer` Role in the namespace:
the cluster's API answers only Szino's IP, so the GitHub runner could not deploy by itself. Here Argo CD runs inside the
cluster and pulls from git; nobody outside needs any right on the cluster. The CI's only job is to write a commit.

**Who owns what:**

| Object                                                     | Owner                       | Why                                                                                            |
| ---------------------------------------------------------- | --------------------------- | ---------------------------------------------------------------------------------------------- |
| AWS resources (RDS, SQS, CloudFront, IAM)                  | Terraform                   | not Kubernetes objects                                                                         |
| the External Secrets operator, its CRDs                    | Terraform                   | cluster-wide: the template's AppProject allows no cluster-wide object from git but a Namespace |
| the `ClusterSecretStore`                                   | Terraform                   | cluster-wide; `conditions` lets only the app's namespace use it                                |
| the namespace `feedback-insights`                          | Argo CD (`CreateNamespace`) | the template's ApplicationSet: one folder of `k8s/apps` = one app = one namespace              |
| the `ExternalSecret`s and everything else in the namespace | git, Argo CD (phase E)      | namespaced app objects                                                                         |

**Fixed secret names, not RDS's own secret.** The helpdesk project let RDS generate the password
(`manage_master_user_password`) into a secret with a random name (`rds!db-<uuid>`); Terraform installed the
ExternalSecret with its ARN. Here the ExternalSecret is in git, and git (a public repository) must not hold an ARN with
the account id in it. So Terraform generates the password as an **ephemeral** value and sends it **write-only** both to
RDS (`password_wo`) and into `feedback-insights/db`: it is in no plan and no state. The ExternalSecret names the secret
by its fixed name.

The catch: Terraform cannot see a write-only value drift. If the database were rebuilt, it would get that apply's
password while the secret kept the old one. `replace_triggered_by = [aws_db_instance.this.id]` on the secret's version
rebuilds it in the same apply, with the same ephemeral value. The live try proves it: the pods connect or they do not.

**Still open, for phase D:** two values hold the account id and belong in the manifests in git: the queue's URL
(`https://sqs.eu-west-1.amazonaws.com/<account>/...`, the worker's `SQS_QUEUE_URL`) and the image's address
(`<account>.dkr.ecr.eu-west-1.amazonaws.com/feedback-insights/api:<sha>`). The helpdesk project's deploy ran in CodeBuild
and knew the account; with GitOps everything is in git. This is a real cost of GitOps with a public repository.

### What the AI part needs

- **No API key.** The worker calls Bedrock with the temporary keys of its Pod Identity role (the ServiceAccount `worker`
  in `feedback-insights`); boto3 finds them itself. Nothing to store, leak or rotate. The api has no AWS rights at all:
  the dispatcher lives in the worker.
- **Two statements for one model.** `eu.amazon.nova-lite-v1:0` is a cross-region inference profile: Bedrock sends the
  call to the model in one of four EU regions (checked on 2026-12-22: `eu-west-3`, `eu-west-1`, `eu-central-1`,
  `eu-north-1`). So `bedrock:InvokeModel` is allowed on the profile, and on the foundation model in any region **only
  with the condition** `bedrock:InferenceProfileArn` = our profile: the model cannot be called around the profile, and no
  other model at all.
- **The queue protects the bill and the user.** Tagging runs in the worker from SQS, not in the request: a slow or
  throttled model call does not hold a web request, a failing message is retried 5 times and then lands in the
  dead-letter queue, where the worker's drain marks the item `failed`. The worker refuses to start if the queue's
  `maxReceiveCount` differs from its `SQS_MAX_RECEIVES`: both come from one tfvars value (`queue_max_receives`).

### Decisions

| Decision                   | Chosen                                                              | Rejected, and why                                                                                                                         |
| -------------------------- | ------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| MySQL version              | `9.7` (major.minor): RDS keeps the patch current                    | `9.7.4` pinned (patches by hand); `9` only (in 9.x every minor is a separate innovation release)                                          |
| TLS to the database        | an own parameter group with `require_secure_transport = 1`          | relying on the default (it is already 1 in `mysql9.7`, checked; a future family or AWS could change it, and the code would not show it)   |
| The DB password            | Terraform, ephemeral, write-only into RDS and a fixed-name secret   | `manage_master_user_password` (a random secret name: the ARN would have to be in git); automatic rotation is lost, a lab does not need it |
| The DLQ's retention        | 14 days; the main queue 1 day                                       | the same on both: a standard queue keeps a message's original age in the DLQ, so a late failure would expire there almost at once         |
| The model's regions in IAM | `*` with the `InferenceProfileArn` condition                        | the four regions listed (a new region in the profile would turn calls into `AccessDenied`)                                                |
| Security headers           | our own policy with a strict `'self'` CSP                           | `Managed-SecurityHeadersPolicy` (no CSP at all)                                                                                           |
| The secret store           | `ClusterSecretStore` from Terraform, limited to the app's namespace | a namespaced `SecretStore` in git (it would need the namespace and the region in git, and every ExternalSecret's access hangs on it)      |
| The scripts' app support   | moved to phase D (before the first apply)                           | in this phase (not needed until the first apply)                                                                                          |

### Open points

- **Phase E:** the pods need the RDS CA bundle (`DB_TLS_CA_PATH`): the app verifies the certificate and the bundle is
  not in the image.
- **Phase H:** the 10 MiB import through CloudFront (30 s origin timeout by default: measure first, then
  `origin_read_timeout`); the CSP in a browser, the dashboard's charts included.
- **The template:** an IAM OIDC provider survived the helpdesk teardown (phase B).

### How to check it

```bash
cd terraform/app
terraform fmt -check && terraform init -backend=false -input=false >/dev/null && terraform validate
grep -rn "manage_master_user_password\|Managed-SecurityHeaders" . || echo "none"   # both replaced
git check-ignore -v terraform.tfvars                                                    # the real values stay local
```

### The code, with its comments

`backend.hcl.example` and `backend_override.tf.example` are the helpdesk project's, unchanged; `.terraform.lock.hcl` is
generated.

`terraform/app/versions.tf`

```hcl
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
```

`terraform/app/providers.tf`

```hcl
provider "aws" {
  region = var.region

  # On every AWS resource of this root. Component tells the app's resources from the platform's:
  # the cost reports and teardown.sh filter by these tags.
  default_tags {
    tags = {
      Project   = var.project_name
      Owner     = var.owner
      ManagedBy = "terraform"
      Component = "app"
    }
  }
}

# ==========================================================================================
# How Terraform logs in to the cluster: exactly like terraform/platform/providers.tf.
# Every request gets a fresh token from `aws eks get-token`, made from the CURRENT AWS identity (me, locally).
# No stored token or kubeconfig file. The cluster comes from cluster.tf (data "aws_eks_cluster").
# ==========================================================================================
locals {
  cluster_auth = {
    host = data.aws_eks_cluster.this.endpoint
    # Trust the API server's TLS certificate: the cluster's own CA, not the operating system's list.
    cluster_ca_certificate = base64decode(data.aws_eks_cluster.this.certificate_authority[0].data)
    exec = {
      api_version = "client.authentication.k8s.io/v1beta1"
      command     = "aws"
      args        = ["eks", "get-token", "--cluster-name", var.cluster_name, "--region", var.region]
    }
  }
}

provider "kubernetes" {
  host                   = local.cluster_auth.host
  cluster_ca_certificate = local.cluster_auth.cluster_ca_certificate

  exec {
    api_version = local.cluster_auth.exec.api_version
    command     = local.cluster_auth.exec.command
    args        = local.cluster_auth.exec.args
  }
}

# helm provider 3.x: `kubernetes` is an attribute (an object), not a block
provider "helm" {
  kubernetes = local.cluster_auth
}
```

`terraform/app/cluster.tf`

```hcl
# ==========================================================================================
# What this root reads from the platform: looked up in AWS by the cluster's NAME, not from the
# infra root's state (terraform_remote_state). The state would give every infra output, and
# reading it needs access to the whole state file; a data source needs only eks:DescribeCluster.
# The cluster must exist: until then this root can be validated, not planned.
# ==========================================================================================
data "aws_eks_cluster" "this" {
  name = var.cluster_name # from terraform.tfvars: the same as in terraform/platform
}

locals {
  vpc_id = data.aws_eks_cluster.this.vpc_config[0].vpc_id # the VPC of the cluster: RDS and the VPC origin go here

  # The cluster was created in the PRIVATE subnets only: the database goes there too, out of reach from the internet.
  private_subnet_ids = data.aws_eks_cluster.this.vpc_config[0].subnet_ids

  # Every node has this security group (system nodes and Karpenter nodes). Pods use their node's
  # security group, so the database allows MySQL's port 3306 from this group only (C2).
  cluster_security_group_id = data.aws_eks_cluster.this.vpc_config[0].cluster_security_group_id
}
```

`terraform/app/variables.tf`

```hcl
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
```

`terraform/app/terraform.tfvars.example`

```hcl
# Copy to terraform.tfvars (git-ignored) and set your own values:
#   cp terraform.tfvars.example terraform.tfvars
# project_name, owner and region: the same as in terraform/infra/ and terraform/platform/
project_name = "my-project"
owner        = "my-name"
region       = "eu-west-1"
# terraform/infra/: terraform output -raw cluster_name (the same as in terraform/platform/)
cluster_name = "my-project-eks"

# ---------- The database (RDS MySQL) ----------
db_instance_class       = "db.t4g.micro"
db_engine_version       = "9.7" # major.minor: the same as mysql:9.7 in the app's CI
db_allocated_storage_gb = 20

# ---------- The queue (SQS) ----------
# The same values go into the worker (phase E). With these: a message lives at most 120 s x 5 = 10 minutes
# in the main queue before the DLQ, so the worker's QUEUE_STALE_MINUTES (30) must stay longer.
queue_visibility_seconds = 120
queue_max_receives       = 5

# ---------- The AI model (Bedrock) ----------
# The same value goes into the worker (BEDROCK_MODEL_ID, phase E). Nova Lite: no use-case form needed.
bedrock_inference_profile_id = "eu.amazon.nova-lite-v1:0"

# ---------- The secrets ----------
# Raise one by one to generate new values (a rotation by hand); 1 for the first build
db_password_version = 1
app_secret_version  = 1

# ---------- GitHub Actions (the frontend deploy role) ----------
# The same two values as in terraform/infra/terraform.tfvars
github_oidc_subject_prefix = "repo:my-org@123456/my-repo@987654321"
github_environment         = "production"

# ---------- External Secrets ----------
# The newest version (it must serve the external-secrets.io/v1 API: chart 0.17 or newer):
#   helm repo add external-secrets https://charts.external-secrets.io && helm search repo external-secrets/external-secrets
external_secrets_chart_version = "3.0.0"
```

`terraform/app/database.tf`

```hcl
# ==========================================================================================
# The database: RDS MySQL in the private subnets, reachable only from the cluster's pods, TLS only.
# ==========================================================================================

# The subnets RDS may put the database in: the cluster's private subnets. RDS wants at least two
# zones even for a single-zone database, so that Multi-AZ can be switched on later.
resource "aws_db_subnet_group" "this" {
  name       = "${var.project_name}-db" # the subnet group's name in RDS
  subnet_ids = local.private_subnet_ids # cluster.tf: the private subnets of the cluster
}

# The database's firewall. No rules inside this block: each rule is a resource of its own below
# (the AWS provider's recommended way). Without an egress block Terraform also removes the
# default "allow all out" rule: a database only answers, it never opens a connection
# (security groups are stateful: the answer to an allowed connection is always let out).
resource "aws_security_group" "db" {
  name        = "${var.project_name}-db"                   # the security group's name
  description = "MySQL, reachable only from the EKS nodes" # shown in the console
  vpc_id      = local.vpc_id                               # cluster.tf: the cluster's VPC
}

# In: port 3306, only from the nodes' security group, so only from the pods (cluster.tf).
resource "aws_vpc_security_group_ingress_rule" "db_from_nodes" {
  security_group_id            = aws_security_group.db.id          # the rule belongs to the database's group
  description                  = "MySQL from the EKS nodes (pods)" # shown in the console
  referenced_security_group_id = local.cluster_security_group_id   # the source: every node of the cluster
  ip_protocol                  = "tcp"                             # MySQL speaks TCP
  from_port                    = 3306                              # MySQL's port
  to_port                      = 3306                              # one port, not a range
}

# The server's settings. Our own group, because the default group of RDS cannot be changed.
# require_secure_transport is already ON in the mysql9.7 defaults (checked on 2026-12-22): written
# down here so that TLS does not depend on a default that another family or AWS could change.
resource "aws_db_parameter_group" "this" {
  name        = "${var.project_name}-mysql"       # the parameter group's name
  family      = "mysql${var.db_engine_version}"   # e.g. mysql9.7: must match the engine version
  description = "MySQL for the app: TLS required" # shown in the console

  # Every connection must use TLS: a password never crosses the network in plain text. The app
  # connects with DB_TLS=true and verifies the certificate and the host name (apps/api, db.py).
  parameter {
    name  = "require_secure_transport" # the MySQL setting
    value = "1"                        # 1 = ON: connections without TLS are refused
  }
}

resource "aws_db_instance" "this" {
  identifier = "${var.project_name}-db" # the instance's name in RDS (and in its DNS name)

  engine                     = "mysql"                          # MySQL Community on RDS
  engine_version             = var.db_engine_version            # major.minor, e.g. 9.7: RDS picks the newest patch
  auto_minor_version_upgrade = true                             # and keeps the patch up to date (the maintenance window)
  instance_class             = var.db_instance_class            # e.g. db.t4g.micro
  parameter_group_name       = aws_db_parameter_group.this.name # TLS required (above)

  allocated_storage = var.db_allocated_storage_gb # the disk in GB
  storage_type      = "gp3"                       # general-purpose SSD: the cheapest that is not magnetic
  storage_encrypted = true                        # with the AWS-managed key (aws/rds): free, nothing to manage

  db_name  = "feedback" # the database the app uses (DB_NAME, as in apps/api/.env.example)
  username = "feedback" # the master user (DB_USER): the app also runs the migrations, so it needs DDL rights
  # The password: generated by Terraform (secrets.tf) as an ephemeral value and sent write-only, so it is
  # in no plan and no state. The same value goes into the secret feedback-insights/db in the same apply.
  # Not manage_master_user_password: RDS would keep it in a secret with a random name (rds!db-<uuid>),
  # and the ExternalSecret in git (Argo CD) needs a fixed name without an account id in it.
  password_wo         = ephemeral.random_password.db.result # write-only: sent to AWS, never stored
  password_wo_version = var.db_password_version             # written only when this number changes

  db_subnet_group_name   = aws_db_subnet_group.this.name # the private subnets (above)
  vpc_security_group_ids = [aws_security_group.db.id]    # only the pods may connect (above)
  publicly_accessible    = false                         # no public IP: reachable only inside the VPC
  multi_az               = false                         # one zone (a lab). Production: true, a standby in another zone at twice the price

  backup_retention_period = 1 # automated backups for 1 day: free up to the size of the database

  # A lab, destroyed after every session: no final snapshot and no deletion protection.
  # Production: skip_final_snapshot = false, deletion_protection = true.
  skip_final_snapshot      = true  # no snapshot when it is destroyed
  deletion_protection      = false # terraform destroy may delete it
  delete_automated_backups = true  # its backups go with it

  apply_immediately = true # changes now, not in the next maintenance window
}
```

`terraform/app/queue.tf`

```hcl
# ==========================================================================================
# The queue of the AI tagging: the worker's dispatcher sends one message per feedback item, the
# worker's loop receives them and calls Bedrock. A message that fails maxReceiveCount times goes to
# the dead-letter queue (DLQ); the worker drains it and marks the item "failed" (apps/api, worker/drain.py).
# ==========================================================================================

# The dead-letter queue: where SQS moves a message after max_receives failed deliveries.
resource "aws_sqs_queue" "dlq" {
  name                      = "${var.project_name}-feedback-dlq" # the queue's name (the end of its URL)
  message_retention_seconds = 1209600                            # 14 days, the maximum: a failed message waits here for the drain or a person
  sqs_managed_sse_enabled   = true                               # encrypted at rest with the SQS-owned key: free, nothing to manage
}

# The main queue.
resource "aws_sqs_queue" "main" {
  name                       = "${var.project_name}-feedback" # the queue's name (the end of its URL)
  visibility_timeout_seconds = var.queue_visibility_seconds   # a received message is hidden this long (the worker also sets it on every receive)
  message_retention_seconds  = 86400                          # 1 day: an item stuck longer gets a new message anyway (QUEUE_STALE_MINUTES)
  receive_wait_time_seconds  = 20                             # long polling: an empty receive waits up to 20 s instead of returning at once (fewer, cheaper calls)
  sqs_managed_sse_enabled    = true                           # encrypted at rest with the SQS-owned key

  # After max_receives deliveries without a delete, SQS moves the message to the DLQ.
  # The worker checks this number against its SQS_MAX_RECEIVES at start and refuses to run if they differ.
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn  # where the message goes
    maxReceiveCount     = var.queue_max_receives # after how many deliveries
  })
}

# Only the main queue may use the DLQ as its dead-letter queue: another queue cannot send its
# failures here by mistake. A separate resource, because inside aws_sqs_queue.dlq it would refer to
# the main queue, which refers to the DLQ: a cycle.
resource "aws_sqs_queue_redrive_allow_policy" "dlq" {
  queue_url = aws_sqs_queue.dlq.id # the DLQ (for SQS queues, id is the URL)

  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"                # only the queues listed below
    sourceQueueArns   = [aws_sqs_queue.main.arn] # the main queue only
  })
}
```

`terraform/app/worker-iam.tf`

```hcl
# ==========================================================================================
# The worker's AWS rights, through EKS Pod Identity: the pod's ServiceAccount gets this role, and
# boto3 finds the temporary keys itself (the default credential chain). No access key, no secret:
# nothing to leak, nothing to rotate. Only the worker has these rights: the api never touches the
# queue or Bedrock (the dispatcher lives in the worker, apps/api settings.py).
# ==========================================================================================

data "aws_caller_identity" "current" {} # this account's id: for the inference profile's ARN

locals {
  # The app's namespace: Argo CD creates it from the folder name k8s/apps/<project_name> (phase E).
  app_namespace = var.project_name

  # The model without the geography prefix: eu.amazon.nova-lite-v1:0 -> amazon.nova-lite-v1:0.
  # The profile routes the call to this model in one of the EU regions.
  bedrock_model_id = regex("^[a-z]+\\.(.+)$", var.bedrock_inference_profile_id)[0]

  # The inference profile's ARN: in our region and our account (cross-region profiles are per account).
  bedrock_profile_arn = "arn:aws:bedrock:${var.region}:${data.aws_caller_identity.current.account_id}:inference-profile/${var.bedrock_inference_profile_id}"
}

data "aws_iam_policy_document" "worker" {
  # The main queue: the dispatcher sends, the loop receives, deletes and extends; the start check reads the redrive policy.
  statement {
    sid = "MainQueue" # a name for the statement (shown in the IAM console)
    actions = [
      "sqs:SendMessage",             # the dispatcher (send_message_batch needs the same permission)
      "sqs:ReceiveMessage",          # the loop
      "sqs:DeleteMessage",           # after a successful tagging (delete_message_batch)
      "sqs:ChangeMessageVisibility", # more time for a slow model call (change_message_visibility_batch)
      "sqs:GetQueueAttributes",      # the start check: RedrivePolicy.maxReceiveCount == SQS_MAX_RECEIVES
    ]
    resources = [aws_sqs_queue.main.arn] # this queue only
  }

  # The DLQ: the drain only reads and deletes. It cannot send: nothing can put a message there but SQS itself.
  statement {
    sid       = "DeadLetterQueue"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage"] # receive the failed message, delete it once the item is "failed"
    resources = [aws_sqs_queue.dlq.arn]                     # this queue only
  }

  # Bedrock, step 1: the inference profile itself.
  statement {
    sid       = "BedrockInferenceProfile"
    actions   = ["bedrock:InvokeModel"]     # Converse needs InvokeModel (not a separate permission)
    resources = [local.bedrock_profile_arn] # this one profile only
  }

  # Bedrock, step 2: the model behind the profile, in whichever EU region the profile picks,
  # and ONLY through the profile: a direct call of the model (or of any other model) is denied.
  statement {
    sid       = "BedrockModelThroughProfile"
    actions   = ["bedrock:InvokeModel"]
    resources = ["arn:aws:bedrock:*::foundation-model/${local.bedrock_model_id}"] # any region: the profile decides

    condition {
      test     = "StringEquals"                # an exact match
      variable = "bedrock:InferenceProfileArn" # set by Bedrock when the call came through a profile
      values   = [local.bedrock_profile_arn]   # our profile
    }
  }
}

# The template's shared module: the Pod Identity trust, the role, the policy and the association,
# the same way the platform's controllers and the helpdesk's External Secrets got theirs.
module "worker_role" {
  source = "../modules/pod-identity-role"

  name = "${var.project_name}-worker" # the IAM role's name

  permissions = {
    policies = {
      queue-and-bedrock = data.aws_iam_policy_document.worker.json # the policy above
    }
  }

  # Which pods get the role: the ServiceAccount "worker" in the app's namespace. The namespace does
  # not have to exist yet: the association is only a name, checked when a pod starts.
  association = {
    cluster_name    = var.cluster_name
    namespace       = local.app_namespace
    service_account = "worker" # the worker Deployment's ServiceAccount (phase E)
  }
}
```

`terraform/app/frontend.tf`

```hcl
# ==========================================================================================
# The frontend: the built React app (static files) in a private S3 bucket, served by CloudFront.
# Nobody reaches the bucket directly: only this CloudFront distribution may read it (OAC).
# The address is CloudFront's own: https://<id>.cloudfront.net (no domain of our own, no certificate to manage).
# ==========================================================================================

# ---------- The bucket ----------
# Bucket names are global across all AWS accounts: the account ID and the region make it unique
# (the same pattern as the state bucket).
resource "aws_s3_bucket" "frontend" {
  bucket = "${var.project_name}-frontend-${data.aws_caller_identity.current.account_id}-${var.region}"

  # A lab: the files are only a build output (CI uploads them again), so destroy may empty the bucket.
  force_destroy = true
}

# All four switches on: no public ACL, no public bucket policy, whatever is written later.
resource "aws_s3_bucket_public_access_block" "frontend" {
  bucket = aws_s3_bucket.frontend.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# ACLs off: only the bucket policy decides who may read (the default for new buckets, written out).
resource "aws_s3_bucket_ownership_controls" "frontend" {
  bucket = aws_s3_bucket.frontend.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# Encrypted with S3's own key (SSE-S3): free, and CloudFront can read it through OAC without a KMS key policy.
resource "aws_s3_bucket_server_side_encryption_configuration" "frontend" {
  bucket = aws_s3_bucket.frontend.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# ---------- Who may read it: only our distribution ----------
# Origin Access Control: CloudFront signs every request to S3 (SigV4), S3 checks the signature.
resource "aws_cloudfront_origin_access_control" "frontend" {
  name                              = "${var.project_name}-frontend"
  description                       = "CloudFront reads the frontend bucket"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

data "aws_iam_policy_document" "frontend_bucket" {
  statement {
    sid       = "CloudFrontReadsTheFiles"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.frontend.arn}/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }

    # Not any CloudFront distribution of any account: only this one.
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.frontend.arn]
    }
  }
}

resource "aws_s3_bucket_policy" "frontend" {
  bucket = aws_s3_bucket.frontend.id
  policy = data.aws_iam_policy_document.frontend_bucket.json

  # The public access block first: with it, a policy that made the bucket public would be refused.
  depends_on = [aws_s3_bucket_public_access_block.frontend]
}

# ---------- The SPA routes ----------
resource "aws_cloudfront_function" "spa_routing" {
  name    = "${var.project_name}-spa-routing"
  runtime = "cloudfront-js-2.0"
  comment = "React routes without a file (/feedback/42) get index.html"
  publish = true
  code    = file("${path.module}/functions/spa-routing.js")
}

# ---------- The distribution ----------
# AWS's managed policies, looked up by name: caching for static files.
data "aws_cloudfront_cache_policy" "caching_optimized" {
  name = "Managed-CachingOptimized"
}

# Our own security headers, not AWS's managed policy: the managed one has no Content-Security-Policy.
# The app's build has no inline script and loads nothing from another origin (apps/frontend, A9),
# so a strict 'self' policy fits. Checked live in a browser in phase H, the dashboard's charts included.
resource "aws_cloudfront_response_headers_policy" "security" {
  name    = "${var.project_name}-security-headers" # the policy's name in CloudFront
  comment = "CSP + HSTS + nosniff + frame and referrer rules" # shown in the console

  security_headers_config {
    # What the browser may load and from where: only our own origin. The most important XSS defence.
    content_security_policy {
      content_security_policy = join("; ", [
        "default-src 'self'",     # everything not listed below: only from our own origin
        "script-src 'self'",      # JavaScript: only our files, no inline script, no eval
        "style-src 'self'",       # CSS: only our files (Tailwind builds one CSS file)
        "img-src 'self' data:",   # images: ours, and data: URLs (small inlined icons)
        "font-src 'self'",        # fonts: ours
        "connect-src 'self'",     # fetch(): only our own /api/* (the same origin through CloudFront)
        "object-src 'none'",      # no <object>, <embed>: plugins are never needed
        "base-uri 'self'",        # a <base> tag cannot redirect our relative URLs elsewhere
        "form-action 'self'",     # forms may submit only to us
        "frame-ancestors 'none'", # nobody may put the app in an iframe (clickjacking)
      ])
      override = true # replaces the header if the origin sent one
    }

    # HTTPS only, for a year: the browser does not even try http:// again (HSTS).
    strict_transport_security {
      access_control_max_age_sec = 31536000 # one year in seconds
      include_subdomains         = true     # *.cloudfront.net is not ours, but our address is a single host anyway
      override                   = true
    }

    # The browser must not guess a file's type: a text file is never run as a script.
    content_type_options {
      override = true # X-Content-Type-Options: nosniff
    }

    # The old twin of frame-ancestors, for old browsers.
    frame_options {
      frame_option = "DENY" # never in a frame
      override     = true
    }

    # Other sites see only our origin in the Referer header, not the full URL (which may hold filters or ids).
    referrer_policy {
      referrer_policy = "strict-origin-when-cross-origin"
      override        = true
    }
  }
}

resource "aws_cloudfront_distribution" "frontend" {
  enabled = true
  # The name shown in the console's list of distributions.
  comment = "${var.project_name}: frontend (S3) and API (Gateway)"
  # What https://<id>.cloudfront.net/ (no path) returns.
  default_root_object = "index.html"
  # Edge locations in Europe and North America only: the cheapest price class.
  price_class = "PriceClass_100"
  # HTTP/2 and HTTP/3 (QUIC) to the browsers: fewer round trips. And answers on IPv6 too, at no extra cost.
  http_version    = "http2and3"
  is_ipv6_enabled = true

  # ---------- Where the files come from: an "origin" (the second one below: the Gateway) ----------
  origin {
    # Our own label: the behaviors below refer to the origin by it.
    origin_id = "frontend-s3"
    # The bucket's address in its region.
    domain_name = aws_s3_bucket.frontend.bucket_regional_domain_name
    # Sign every request to the bucket (the OAC above): this is what the bucket policy lets in.
    origin_access_control_id = aws_cloudfront_origin_access_control.frontend.id
  }

  # The second origin: the platform's Gateway through the VPC origin (api.tf).
  origin {
    # Our own label: the /api/* behavior below refers to the origin by it.
    origin_id = "gateway-nlb"
    # The NLB's DNS name. It is private, but CloudFront resolves it inside the VPC.
    domain_name = data.aws_lb.gateway.dns_name

    vpc_origin_config {
      vpc_origin_id = aws_cloudfront_vpc_origin.gateway.id
    }
  }

  # ---------- What to do with a request: a "behavior" (this one: every path; /api/* is below) ----------
  default_cache_behavior {
    # Send the request to the origin above.
    target_origin_id = "frontend-s3"
    # http:// gets a 301 redirect to https://.
    viewer_protocol_policy = "redirect-to-https"
    # Read only: static files take no POST or DELETE. Both methods are cached at the edge.
    allowed_methods = ["GET", "HEAD"]
    cached_methods  = ["GET", "HEAD"]
    # gzip / brotli for the browsers that accept it: smaller JS and CSS.
    compress = true

    # How long an edge location keeps a file, and what the cache key is (AWS-managed: the path only).
    cache_policy_id = data.aws_cloudfront_cache_policy.caching_optimized.id
    # Headers added to every answer: CSP, HSTS, X-Content-Type-Options, X-Frame-Options, Referrer-Policy...
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id

    # Runs before the cache is even checked: /feedback/42 becomes /index.html (functions/spa-routing.js).
    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.spa_routing.arn
    }
  }

  # ---------- /api/*: to the backend (FastAPI: only /api/*; /healthz, /readyz and /metrics stay inside the cluster) ----------
  # An ordered behavior is checked before the default one: /api/* goes here, everything else to S3.
  ordered_cache_behavior {
    path_pattern     = "/api/*"
    target_origin_id = "gateway-nlb"
    # https-only, not redirect-to-https: a 301 for a POST would make the browser send it again as a GET.
    viewer_protocol_policy = "https-only"
    # Every method: the API writes (POST, PATCH, DELETE). Only GET and HEAD could be cached at all.
    allowed_methods = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods  = ["GET", "HEAD"]
    compress        = true

    # Nothing cached: the answers belong to the logged-in user (api.tf).
    cache_policy_id = data.aws_cloudfront_cache_policy.caching_disabled.id
    # The whole request passed on: Host, Authorization, cookies, query strings (api.tf).
    origin_request_policy_id = data.aws_cloudfront_origin_request_policy.all_viewer.id
    # The same security headers as the frontend's answers.
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id
  }

  # A required block: no country is blocked.
  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  # CloudFront's own certificate for *.cloudfront.net: no domain, no ACM certificate.
  viewer_certificate {
    cloudfront_default_certificate = true
  }
}
```

`terraform/app/functions/spa-routing.js`

```js
// CloudFront Function, viewer request: the React app's routes (/feedback/42) are not files in the bucket.
// A path whose last part has no dot gets the app's index.html; the browser keeps its URL and React Router
// shows the page. Paths with a dot (/assets/index-3f2c1ab.js, /favicon.ico) are files: left as they are.
// Runtime cloudfront-js-2.0: plain JavaScript, no imports, a few milliseconds at most.
function handler(event) {
  var request = event.request;
  var lastPart = request.uri.split("/").pop();

  if (lastPart.indexOf(".") === -1) {
    request.uri = "/index.html";
  }

  return request;
}
```

`terraform/app/api.tf`

```hcl
# ==========================================================================================
# The API: CloudFront sends /api/* to the platform's Gateway (Envoy) through a VPC origin.
# The Gateway's NLB is INTERNAL (platform tfvars: gateway.scheme = "internal"): it has no public
# address at all. CloudFront reaches it from inside the VPC, over AWS's own network, so nobody
# can skip CloudFront, and no secret has to be shared between CloudFront and the Gateway.
# ==========================================================================================

# The NLB is made by the AWS Load Balancer Controller for Envoy's Service, not by Terraform, so it is
# looked up by the tags the controller puts on every load balancer it makes. Envoy's is the only
# LoadBalancer Service in the cluster; if a second one ever appears, this lookup stops with an error
# ("multiple load balancers") instead of picking one of them.
data "aws_lb" "gateway" {
  tags = {
    "elbv2.k8s.aws/cluster"    = var.cluster_name
    "service.k8s.aws/resource" = "LoadBalancer"
  }
}

# The VPC origin: CloudFront puts its own network interfaces into the VPC and talks to the internal
# NLB through them. Creating and deleting it takes 10-15 minutes each (CloudFront deploys it everywhere).
resource "aws_cloudfront_vpc_origin" "gateway" {
  vpc_origin_endpoint_config {
    # Our own label, shown in the CloudFront console.
    name = "${var.project_name}-gateway"
    # Which load balancer: the internal NLB found above.
    arn = data.aws_lb.gateway.arn
    # The Gateway listens on HTTP 80 only (the template's listener). The traffic stays inside AWS.
    http_port              = 80
    https_port             = 443
    origin_protocol_policy = "http-only"

    # Required even with http-only: the TLS versions CloudFront would use towards the origin over HTTPS.
    origin_ssl_protocols {
      items    = ["TLSv1.2"]
      quantity = 1
    }
  }
}

# AWS's managed policies for an API: nothing cached, and every part of the request passed on.
data "aws_cloudfront_cache_policy" "caching_disabled" {
  name = "Managed-CachingDisabled"
}

# Every header (Host and Authorization too), every cookie, every query string goes to the backend.
# The session cookie (Path=/api) and the X-CSRF-Token header must reach the app: AllViewer passes both.
data "aws_cloudfront_origin_request_policy" "all_viewer" {
  name = "Managed-AllViewer"
}
```

`terraform/app/secrets.tf`

```hcl
# ==========================================================================================
# The app's secrets in AWS Secrets Manager, under FIXED names: the ExternalSecrets in git (Argo CD)
# refer to them by name, so git holds no ARN and no account id. Terraform generates the values but
# NEVER keeps them: an ephemeral value goes through a write-only argument, so it is in no plan and no state.
#
#   feedback-insights/db   DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD   the api, the worker, the Jobs
#   feedback-insights/app  ADMIN_PASSWORD                                    only the create-admin Job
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
  name                    = "${var.project_name}/app"                             # the fixed name the ExternalSecret uses
  description             = "The app's own secrets: the first admin's password" # shown in the console
  recovery_window_in_days = 0                                                     # deleted at once on destroy (as above)
}

resource "aws_secretsmanager_secret_version" "app" {
  secret_id = aws_secretsmanager_secret.app.id # the secret above

  secret_string_wo = jsonencode({
    ADMIN_PASSWORD = ephemeral.random_password.admin.result # read by the create-admin Job only (phase E)
  })
  secret_string_wo_version = var.app_secret_version # new values: raise it by one in the tfvars and apply
}
```

`terraform/app/iam.tf`

```hcl
# ==========================================================================================
# Who may do what for the app, apart from the worker (worker-iam.tf):
#   - GitHub Actions, frontend: upload the built files to the bucket and refresh CloudFront's cache.
#   - External Secrets (Pod Identity): read the app's two secrets, nothing else.
# No backend deploy role here, unlike the helpdesk project (CodeBuild + kubectl): with GitOps, Argo CD
# inside the cluster pulls the manifests from git, so nobody outside needs rights on the cluster.
# ==========================================================================================

# ---------- GitHub Actions: who may assume the deploy roles ----------
# The GitHub OIDC provider: one per AWS account, created earlier (infra: create_github_oidc_provider). Only looked up.
data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}

# The trust policy of the deploy role: a GitHub token, for THIS repository, from a job that runs in the
# production environment. That environment only allows main and needs my approval (github-setup.sh).
data "aws_iam_policy_document" "github_deploy_trust" {
  statement {
    # An outside identity (GitHub) with a token, not an AWS user or service.
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"                                       # an identity provider, not an AWS account
      identifiers = [data.aws_iam_openid_connect_provider.github.arn] # GitHub's
    }

    # The token is meant for AWS STS.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # Which repository and which situation. With a GitHub environment, `sub` ends in :environment:<name>.
    # Without this condition, ANY repository on GitHub could assume the role.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["${var.github_oidc_subject_prefix}:environment:${var.github_environment}"]
    }
  }
}

# ---------- GitHub Actions: the frontend upload ----------
resource "aws_iam_role" "github_frontend" {
  name               = "${var.project_name}-gha-frontend"                    # the role's name
  assume_role_policy = data.aws_iam_policy_document.github_deploy_trust.json # only this repo's production jobs
}

data "aws_iam_policy_document" "github_frontend" {
  # aws s3 sync lists the bucket to see what is already there (and what to delete with --delete).
  statement {
    sid       = "ListTheBucket"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.frontend.arn] # the bucket itself: listing is a bucket action
  }

  # Upload and delete files: only in this bucket.
  statement {
    sid       = "WriteTheFiles"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.frontend.arn}/*"] # the objects in it: /* after the bucket's ARN
  }

  # After an upload: tell CloudFront to drop its cached index.html (and wait until it did).
  statement {
    sid       = "RefreshTheCache"
    actions   = ["cloudfront:CreateInvalidation", "cloudfront:GetInvalidation"]
    resources = [aws_cloudfront_distribution.frontend.arn] # this distribution only
  }
}

# An inline policy: it belongs to this one role and is deleted with it (like the template's ecr-push).
resource "aws_iam_role_policy" "github_frontend" {
  name   = "frontend-deploy"
  role   = aws_iam_role.github_frontend.id
  policy = data.aws_iam_policy_document.github_frontend.json
}

# ---------- External Secrets: read the app's secrets (Pod Identity) ----------
locals {
  # Where External Secrets runs: external-secrets.tf installs it with exactly these names.
  # The association below gives the role to this ServiceAccount in this namespace.
  external_secrets_namespace       = "external-secrets"
  external_secrets_service_account = "external-secrets"
}

data "aws_iam_policy_document" "external_secrets" {
  # Read the app's two secrets (secrets.tf). Nothing else: not another project's, not the platform's.
  statement {
    sid     = "ReadTheAppSecrets"
    actions = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"] # read only
    resources = [
      aws_secretsmanager_secret.db.arn,  # feedback-insights/db
      aws_secretsmanager_secret.app.arn, # feedback-insights/app
    ]
  }
}

# The template's shared module: the Pod Identity trust, the role, the policy and the association.
module "external_secrets_role" {
  source = "../modules/pod-identity-role"

  name = "${var.project_name}-external-secrets" # the IAM role's name

  permissions = {
    policies = {
      read-secrets = data.aws_iam_policy_document.external_secrets.json # the policy above
    }
  }

  association = {
    cluster_name    = var.cluster_name
    namespace       = local.external_secrets_namespace
    service_account = local.external_secrets_service_account
  }
}
```

`terraform/app/external-secrets.tf`

```hcl
# ==========================================================================================
# External Secrets: copies the app's two secrets from AWS Secrets Manager into Kubernetes Secrets.
#
#   Secrets Manager ──(Pod Identity role, iam.tf)──► External Secrets ──► Secret in feedback-insights
#
# Who owns what, with GitOps (unlike the helpdesk project, where Terraform installed all of it):
#   - Terraform (here): the operator (CRDs, controller, webhook) and the ClusterSecretStore. Both are
#     cluster-wide, and the template's Argo CD project allows no cluster-wide object from git but a Namespace.
#   - git, Argo CD (phase E): the ExternalSecrets, namespaced objects in the app's namespace. They name the
#     secrets by their fixed names (secrets.tf), so git holds no ARN and no account id.
# ==========================================================================================

# ---------- The operator's namespace ----------
resource "kubernetes_namespace_v1" "external_secrets" {
  metadata {
    name = local.external_secrets_namespace # "external-secrets": the Pod Identity association expects it (iam.tf)

    labels = {
      # baseline: no privileged pods, no host network or host paths. The chart's pods are meant to meet
      # restricted too: warn shows it at install if they do not.
      "pod-security.kubernetes.io/enforce" = "baseline"
      "pod-security.kubernetes.io/warn"    = "restricted"
    }
  }
}

# ---------- The operator ----------
resource "helm_release" "external_secrets" {
  name       = "external-secrets"
  repository = "https://charts.external-secrets.io"
  chart      = "external-secrets"
  version    = var.external_secrets_chart_version # pinned: an upgrade is a tfvars change, seen in the plan
  namespace  = kubernetes_namespace_v1.external_secrets.metadata[0].name

  # Wait until every pod is ready (the webhook too): the ClusterSecretStore below is checked by that webhook.
  wait    = true
  timeout = 600 # seconds: a new Karpenter node may have to start first

  values = [yamlencode({
    # The CRDs (ClusterSecretStore, ExternalSecret...) come with the chart.
    installCRDs = true

    # The ServiceAccount the Pod Identity association names (iam.tf): the same name, or no AWS credentials.
    serviceAccount = {
      create = true
      name   = local.external_secrets_service_account
    }

    # On the Karpenter nodes (node-role=apps), like the platform's observability: the two system nodes are
    # full (at most 17 pods each). Three pods: the controller, its webhook, its cert controller.
    nodeSelector   = { "node-role" = "apps" }
    webhook        = { nodeSelector = { "node-role" = "apps" } }
    certController = { nodeSelector = { "node-role" = "apps" } }
  })]

  # The association first: a pod gets its Pod Identity credentials when it starts, not later.
  depends_on = [module.external_secrets_role]
}

# ---------- Our chart: the ClusterSecretStore ----------
# A local chart, not kubernetes_manifest: the CRD exists only after the release above (the same reason as the
# platform's Karpenter nodes and Gateway). chartHash: an edited template is a change of the values.
locals {
  secret_store_chart_dir  = "${path.module}/charts/cluster-secret-store"
  secret_store_chart_hash = sha1(join("", [for f in fileset(local.secret_store_chart_dir, "**") : filesha1("${local.secret_store_chart_dir}/${f}")]))
}

resource "helm_release" "cluster_secret_store" {
  name      = "cluster-secret-store"
  chart     = local.secret_store_chart_dir
  namespace = kubernetes_namespace_v1.external_secrets.metadata[0].name # the release's own records; the store is cluster-wide

  values = [yamlencode({
    chartHash = local.secret_store_chart_hash # unused by the templates: only to trigger an upgrade

    region     = var.region          # Secrets Manager in our region
    namespaces = [local.app_namespace] # only the app's namespace may use the store (worker-iam.tf: the project name)
  })]

  depends_on = [helm_release.external_secrets]
}
```

`terraform/app/charts/cluster-secret-store/Chart.yaml`

```yaml
apiVersion: v2
name: cluster-secret-store
description: The ClusterSecretStore of AWS Secrets Manager (Terraform installs it after the External Secrets CRDs)
type: application
version: 0.1.0
```

`terraform/app/charts/cluster-secret-store/values.yaml`

```yaml
# Every value comes from Terraform (terraform/app/external-secrets.tf). Empty here on purpose: the template uses
# `required`, so a missing value fails the install with a clear message instead of a store nobody can use.
region: ""
# The namespaces whose ExternalSecrets may use the store (the app's only)
namespaces: []
```

`terraform/app/charts/cluster-secret-store/ci/test-values.yaml`

```yaml
# Test values for CI only (helm lint / helm template in .github/workflows/terraform-pr.yml).
# The real values come from Terraform (terraform/app/external-secrets.tf); values.yaml stays empty on purpose.
region: eu-west-1
namespaces:
  - my-project
```

`terraform/app/charts/cluster-secret-store/templates/clustersecretstore.yaml`

```yaml
# WHERE the secrets come from: AWS Secrets Manager in our region.
# No `auth` block: External Secrets uses its own controller's credentials, the Pod Identity role of
# terraform/app/iam.tf, which may read exactly two secrets.
# Cluster-wide, so Terraform can own it while the app's namespace belongs to Argo CD (the ExternalSecrets
# there come from git). `conditions`: only the listed namespaces may use it, no other project's.
apiVersion: external-secrets.io/v1
kind: ClusterSecretStore
metadata:
  name: aws-secrets-manager
spec:
  conditions:
    - namespaces:
        {{- range required "namespaces is required" .Values.namespaces }}
        - {{ . | quote }}
        {{- end }}
  provider:
    aws:
      service: SecretsManager
      region: {{ required "region is required" .Values.region | quote }}
```

`terraform/app/outputs.tf`

```hcl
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
  description = "External Secrets' Pod Identity role (reads the two secrets)."
  value       = module.external_secrets_role.role_arn
}
```

`.github/workflows/terraform-pr.yml` (the changed step)

```yaml
# -backend=false: no state access needed for validate, so no AWS credentials either.
# app: the project's own root (RDS, SQS, CloudFront, the worker's role), validated like the template's.
- name: terraform validate (every root)
  run: |
    for root in bootstrap infra platform account app; do
      echo "::group::terraform/$root"
      terraform -chdir="terraform/$root" init -backend=false -input=false
      terraform -chdir="terraform/$root" validate
      echo "::endgroup::"
    done
```

---

## Phase D: keeping the account id out of git, the scripts

### What was done

- **Decided: how the two account-specific values stay out of git** (the open point of phase C). Szino accepted both
  proposals.
- **A third secret, `feedback-insights/config`** (`secrets.tf`): the queues' URLs, and with them the queue settings and
  the model, all from the tfvars. External Secrets may read it (`iam.tf`).
- **The scripts know the app root**, taken over from the helpdesk project and changed where GitOps differs:
  `apply-all.sh`, `teardown.sh`, `github-ci-secrets.sh`, `cost-estimate.sh`, `lib/common.sh`.
- **No live try in between** (Szino's decision, as in the helpdesk project): everything is built once, in phase H, and
  fixed there.

### The two values with the account id

| Value                                             | Chosen                                                                                                                  | Rejected, and why                                                                                                                                                                                                                                                       |
| ------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| The queues' URLs (`SQS_QUEUE_URL`, `SQS_DLQ_URL`) | **a third fixed-name secret**, `feedback-insights/config`, brought into the pods by External Secrets like the other two | the app looks the URL up by the queue's name with `GetQueueUrl` (a change in the app and one more IAM right); a ConfigMap written by Terraform into the namespace (two owners of one namespace: Terraform and Argo CD)                                                  |
| The image's address                               | **GHCR** (`ghcr.io/szino/feedback-insights-cloud-native/api`), public; built in phase F                                 | ECR with Terraform overriding the image name in the ApplicationSet (a change in the template's gitops module, and the image's name and tag would come from two places); Argo CD Image Updater with ECR (it writes the full address, account id included, back into git) |

**The config secret holds no secret.** It is a secret because External Secrets is the one way this project brings
values made by Terraform into the pods without git. It also became the single source of the values that must agree
with the AWS side: `SQS_MAX_RECEIVES` is the redrive policy's `maxReceiveCount` (the worker refuses to start
otherwise), `SQS_VISIBILITY_SECONDS` the queue's, `BEDROCK_MODEL_ID` the profile the worker's role allows. They come from
one tfvars value each, so they cannot drift apart. A normal `secret_string`, not write-only: nothing secret, so it may
be in the state, and Terraform updates it when a value changes.

**GHCR, so ECR goes unused.** `ecr_repositories = ["api"]` stays in the infra tfvars: an empty list would leave the
template's `ecr-push` role with a policy statement without resources, which IAM refuses. An empty repository costs
nothing. To the template's list: allow an empty `ecr_repositories`.

**A trap for phase F, already seen.** The new image's tag must get into git, and `main` takes only pull requests. A
pull request opened with the workflow's own `GITHUB_TOKEN` starts no workflow, so the required checks would never run
and the pull request would wait for ever. Phase F needs another way (a GitHub App's token, or something else).

### The scripts: what GitOps changed

| Script                 | From the helpdesk project                                                                                                                                                                         | Different here                                                                                                                                                                                                                                                      |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `apply-all.sh`         | the app root after the platform (it reads the cluster and the Gateway's NLB); the same `project_name`, `owner`, `region` and GitHub subject as the other roots; the Gateway internal; the summary | no `kubectl_version` check (no CodeBuild); **a new check: `enable_gitops = true`**, because nothing else would deploy the app; the summary shows the first admin's password (`ADMIN_PASSWORD`)                                                                      |
| `teardown.sh`          | the app root destroyed while the cluster and the NLB exist; stop if it has a state but the cluster is gone; `backend_override.tf` back; RDS and CloudFront in the report                          | **step 2b, after Argo CD's step 2**, not before it as in the helpdesk project: the app's namespace is Argo CD's, so its Applications go first; `external-secrets` is kept in step 2 (its owner, the app root, deletes it); SQS queues and secrets in the report too |
| `github-ci-secrets.sh` | the app's values copied into the `production` environment after the app root's apply                                                                                                              | **only the frontend's**: `AWS_ROLE_FRONTEND_ARN`, `FRONTEND_BUCKET`, `CLOUDFRONT_DISTRIBUTION_ID`; no backend deploy role and no CodeBuild project                                                                                                                  |
| `cost-estimate.sh`     | a database line from the app's tfvars                                                                                                                                                             | MySQL's list price, 3 secrets                                                                                                                                                                                                                                       |
| `lib/common.sh`        | `gateway_scheme` (internal or internet-facing, asked from the cluster)                                                                                                                            | the same                                                                                                                                                                                                                                                            |

**The first sync may fail, and that is fine.** `apply-all.sh` builds the platform (with Argo CD) before the app root.
When the app's manifests are in git (phase E), Argo CD tries to create the ExternalSecrets before the app root has
installed the External Secrets CRDs and the `ClusterSecretStore`. That sync fails and a later one succeeds. Phase H
watches it.

`cost-estimate.sh --app-nodes 1` with the example tfvars now shows a line
`database: RDS db.t4g.micro, 20 GB gp3, 3 secrets  0.023 USD/h`.

### How to check it

```bash
cd scripts && shellcheck -x apply-all.sh teardown.sh github-ci-secrets.sh cost-estimate.sh lib/common.sh && cd ..
./scripts/cost-estimate.sh --app-nodes 1        # a database line
cd terraform/app && terraform fmt -check && terraform validate && cd ../..
```

### The code, with its comments

The whole changed files.

`terraform/app/secrets.tf`

```hcl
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
  name                    = "${var.project_name}/config"                           # the fixed name the ExternalSecret uses
  description             = "The app's settings from Terraform (queue URLs, the model)" # shown in the console
  recovery_window_in_days = 0                                                        # deleted at once on destroy (as above)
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
```

`terraform/app/iam.tf`

```hcl
# ==========================================================================================
# Who may do what for the app, apart from the worker (worker-iam.tf):
#   - GitHub Actions, frontend: upload the built files to the bucket and refresh CloudFront's cache.
#   - External Secrets (Pod Identity): read the app's three secrets, nothing else.
# No backend deploy role here, unlike the helpdesk project (CodeBuild + kubectl): with GitOps, Argo CD
# inside the cluster pulls the manifests from git, so nobody outside needs rights on the cluster.
# ==========================================================================================

# ---------- GitHub Actions: who may assume the deploy roles ----------
# The GitHub OIDC provider: one per AWS account, created earlier (infra: create_github_oidc_provider). Only looked up.
data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}

# The trust policy of the deploy role: a GitHub token, for THIS repository, from a job that runs in the
# production environment. That environment only allows main and needs my approval (github-setup.sh).
data "aws_iam_policy_document" "github_deploy_trust" {
  statement {
    # An outside identity (GitHub) with a token, not an AWS user or service.
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"                                       # an identity provider, not an AWS account
      identifiers = [data.aws_iam_openid_connect_provider.github.arn] # GitHub's
    }

    # The token is meant for AWS STS.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # Which repository and which situation. With a GitHub environment, `sub` ends in :environment:<name>.
    # Without this condition, ANY repository on GitHub could assume the role.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["${var.github_oidc_subject_prefix}:environment:${var.github_environment}"]
    }
  }
}

# ---------- GitHub Actions: the frontend upload ----------
resource "aws_iam_role" "github_frontend" {
  name               = "${var.project_name}-gha-frontend"                    # the role's name
  assume_role_policy = data.aws_iam_policy_document.github_deploy_trust.json # only this repo's production jobs
}

data "aws_iam_policy_document" "github_frontend" {
  # aws s3 sync lists the bucket to see what is already there (and what to delete with --delete).
  statement {
    sid       = "ListTheBucket"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.frontend.arn] # the bucket itself: listing is a bucket action
  }

  # Upload and delete files: only in this bucket.
  statement {
    sid       = "WriteTheFiles"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.frontend.arn}/*"] # the objects in it: /* after the bucket's ARN
  }

  # After an upload: tell CloudFront to drop its cached index.html (and wait until it did).
  statement {
    sid       = "RefreshTheCache"
    actions   = ["cloudfront:CreateInvalidation", "cloudfront:GetInvalidation"]
    resources = [aws_cloudfront_distribution.frontend.arn] # this distribution only
  }
}

# An inline policy: it belongs to this one role and is deleted with it (like the template's ecr-push).
resource "aws_iam_role_policy" "github_frontend" {
  name   = "frontend-deploy"
  role   = aws_iam_role.github_frontend.id
  policy = data.aws_iam_policy_document.github_frontend.json
}

# ---------- External Secrets: read the app's secrets (Pod Identity) ----------
locals {
  # Where External Secrets runs: external-secrets.tf installs it with exactly these names.
  # The association below gives the role to this ServiceAccount in this namespace.
  external_secrets_namespace       = "external-secrets"
  external_secrets_service_account = "external-secrets"
}

data "aws_iam_policy_document" "external_secrets" {
  # Read the app's three secrets (secrets.tf). Nothing else: not another project's, not the platform's.
  statement {
    sid     = "ReadTheAppSecrets"
    actions = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"] # read only
    resources = [
      aws_secretsmanager_secret.db.arn,  # feedback-insights/db
      aws_secretsmanager_secret.app.arn,    # feedback-insights/app
      aws_secretsmanager_secret.config.arn, # feedback-insights/config
    ]
  }
}

# The template's shared module: the Pod Identity trust, the role, the policy and the association.
module "external_secrets_role" {
  source = "../modules/pod-identity-role"

  name = "${var.project_name}-external-secrets" # the IAM role's name

  permissions = {
    policies = {
      read-secrets = data.aws_iam_policy_document.external_secrets.json # the policy above
    }
  }

  association = {
    cluster_name    = var.cluster_name
    namespace       = local.external_secrets_namespace
    service_account = local.external_secrets_service_account
  }
}
```

`terraform/app/outputs.tf`

```hcl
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
```

`scripts/apply-all.sh`

```bash
#!/usr/bin/env bash
# ==========================================================================================
# Build the whole environment: bootstrap -> infra -> (GitHub CI) -> platform -> app.
# app (terraform/app: the project's own AWS parts) only if terraform/app/terraform.tfvars exists: without it the
# script builds the platform alone, like the template's.
# Every root: plan to a file, you see it, you approve it, exactly that plan is applied (no auto-approve).
# Safe to run again: Terraform does not create what already exists, so after a failure just start it again.
# Needs: terraform, aws (logged in), kubectl, helm, jq, curl, git; gh only for the CI step.
# Before: terraform.tfvars in the roots (from the *.example files), scripts/github-setup.sh once.
#
# Usage:  ./scripts/apply-all.sh
# Then:   ./scripts/smoke-test.sh     and at the end     ./scripts/teardown.sh
# ==========================================================================================
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

BOOTSTRAP="$TF_DIR/bootstrap"
INFRA="$TF_DIR/infra"
PLATFORM="$TF_DIR/platform"
APP="$TF_DIR/app"
# The project's own root takes part only when it is configured. Decided once, here: every later step asks $with_app.
with_app=false
[ -f "$APP/terraform.tfvars" ] && with_app=true

# ---------- 0. Preconditions: everything that would otherwise fail in the middle of a 20-minute apply ----------
log "Checks"
require_tools terraform aws kubectl helm jq curl git
require_aws
info "$(terraform version | head -n 1)"

for dir in "$BOOTSTRAP" "$INFRA" "$PLATFORM"; do
  [ -f "$dir/terraform.tfvars" ] || fail "$dir/terraform.tfvars not found: copy terraform.tfvars.example and fill it in"
done

project=$(tfvar "$BOOTSTRAP/terraform.tfvars" project_name)
owner=$(tfvar "$BOOTSTRAP/terraform.tfvars" owner)
region=$(tfvar "$BOOTSTRAP/terraform.tfvars" region)
roots_to_compare=("$INFRA" "$PLATFORM")
[ "$with_app" = true ] && roots_to_compare+=("$APP")
for dir in "${roots_to_compare[@]}"; do
  for name in project_name owner region; do
    [ "$(tfvar "$dir/terraform.tfvars" "$name")" = "$(tfvar "$BOOTSTRAP/terraform.tfvars" "$name")" ] \
      || fail "$name differs in $dir/terraform.tfvars and terraform/bootstrap/terraform.tfvars"
  done
done
info "project: $project, owner: $owner, region: $region"
if [ "$with_app" = true ]; then
  info "the project's own root (terraform/app) is configured: it is built after the platform"
else
  info "no terraform/app/terraform.tfvars: the platform only"
fi

# Without an access entry for you, kubectl gets 401 after the apply (md 7). SSO session ARNs look
# different from the role ARN in the tfvars, so only a warning.
caller=$(aws sts get-caller-identity --query Arn --output text)
grep -qF "\"$caller\"" "$INFRA/terraform.tfvars" \
  || warn "you ($caller) are not in cluster_admin_principal_arns: kubectl and the platform root need cluster access"

# The EKS endpoint accepts only public_access_cidrs: with a new IP the platform root cannot reach the cluster
my_ip=$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')
grep -qF "\"$my_ip/32\"" "$INFRA/terraform.tfvars" \
  || fail "your public IP $my_ip/32 is not in public_access_cidrs (terraform/infra/terraform.tfvars): update it first"
info "public IP $my_ip/32 is allowed"

# The CI roles trust only tokens whose `sub` starts with github_oidc_subject_prefix. GitHub decides the format
# (immutable subject: repo:owner@id/repo@id), so compare it with what this repository really sends.
oidc_prefix=$(tfvar "$INFRA/terraform.tfvars" github_oidc_subject_prefix)
[ -n "$oidc_prefix" ] || fail "github_oidc_subject_prefix is missing from terraform/infra/terraform.tfvars"
if command -v gh > /dev/null && gh auth status > /dev/null 2>&1; then
  repo=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
  oidc_sub=$(gh api "repos/$repo/actions/oidc/customization/sub")
  if [ "$(jq -r .use_default <<< "$oidc_sub")" != "true" ]; then
    warn "$repo uses a custom OIDC sub template: check github_oidc_subject_prefix by hand"
  else
    expected=$(jq -r --arg r "$repo" '.sub_claim_prefix // ("repo:" + $r)' <<< "$oidc_sub")
    [ "$oidc_prefix" = "$expected" ] \
      || fail "github_oidc_subject_prefix is \"$oidc_prefix\", but $repo sends \"$expected\": the CI roles would refuse every token"
    info "GitHub OIDC subject: $oidc_prefix"
  fi
else
  info "gh is not available: github_oidc_subject_prefix is not compared with GitHub"
fi

# The app root's settings that must agree with the other roots. Checked now, not after a 20-minute infra apply.
if [ "$with_app" = true ]; then
  # The frontend deploy role trusts the same GitHub subject as the CI roles of infra
  [ "$(tfvar "$APP/terraform.tfvars" github_oidc_subject_prefix)" = "$oidc_prefix" ] \
    || fail "github_oidc_subject_prefix differs in terraform/app and terraform/infra: the deploy role would refuse GitHub's tokens"
  # CloudFront reaches the API through a VPC origin: that needs an INTERNAL load balancer
  grep -Eq '^[[:space:]]*scheme[[:space:]]*=[[:space:]]*"internal"' "$PLATFORM/terraform.tfvars" \
    || fail "the app needs the platform's Gateway internal: set gateway.scheme = \"internal\" in terraform/platform/terraform.tfvars"
  # The app's Kubernetes side (Deployments, ExternalSecrets, Jobs) is deployed by Argo CD from git: without
  # GitOps nothing would run it (this project has no push deploy, unlike the helpdesk project)
  [ "$(tfvar_raw "$PLATFORM/terraform.tfvars" enable_gitops)" = "true" ] \
    || fail "the app is deployed by Argo CD: set enable_gitops = true in terraform/platform/terraform.tfvars"
fi

# Elastic IPs: one per NAT gateway, and the quota (5 per region by default) is shared by the whole AWS account.
# Ours (tag Project) do not count: on a re-run they already exist.
nat_count=$(tfvar_raw "$INFRA/terraform.tfvars" az_count)
[ "$(tfvar_raw "$INFRA/terraform.tfvars" single_nat_gateway)" = "true" ] && nat_count=1
eip_used=$(aws ec2 describe-addresses --region "$region" --query 'length(Addresses)' --output text)
eip_ours=$(aws ec2 describe-addresses --region "$region" --filters "Name=tag:Project,Values=$project" \
  --query 'length(Addresses)' --output text)
eip_quota=$(aws service-quotas get-service-quota --region "$region" --service-code ec2 --quota-code L-0263D0A3 \
  --query 'Quota.Value' --output text 2> /dev/null || echo 5)
eip_free=$(( ${eip_quota%.*} - eip_used + eip_ours ))
[ "$eip_free" -ge "$nat_count" ] \
  || fail "only $eip_free Elastic IP(s) free in $region (quota ${eip_quota%.*}, used $eip_used), the NAT gateways need $nat_count"
info "Elastic IPs: $nat_count needed, $eip_free free in $region"

# Spot nodes need the account-wide service-linked role AWSServiceRoleForEC2Spot before the first spot launch.
# Karpenter's policy may not create it (by design): without it every node silently falls back to on-demand
# (live test 2). One-time and free; teardown.sh does not delete it.
if [ "$(tfvar_raw "$PLATFORM/terraform.tfvars" enable_karpenter)" = "true" ] \
  && grep -E '^[[:space:]]*capacity_types[[:space:]]*=' "$PLATFORM/terraform.tfvars" | grep -q '"spot"'; then
  if aws iam get-role --role-name AWSServiceRoleForEC2Spot > /dev/null 2>&1; then
    info "EC2 Spot service-linked role: exists"
  elif confirm "The EC2 Spot service-linked role is missing: Karpenter could launch on-demand nodes only. Create it now (one-time, account-wide, free)?"; then
    aws iam create-service-linked-role --aws-service-name spot.amazonaws.com > /dev/null
    info "EC2 Spot service-linked role: created"
  else
    warn "no EC2 Spot service-linked role: Karpenter launches on-demand nodes only (more expensive)"
  fi
fi

# CI plans with an uploaded COPY of the infra tfvars: warn if the local file changed since then
check_ci_tfvars_copy

log "Cost (scripts/cost-estimate.sh: from the switches in the tfvars, prices of live test 2)"
"$SCRIPT_DIR/cost-estimate.sh"
if cost_guardian_installed; then
  info "cost guardian: installed (it mails you if the environment is left running)"
else
  warn "the cost guardian is not installed: nothing warns you if you forget the teardown (./scripts/cost-guardian.sh apply)"
fi
warn "this creates billed AWS resources. When you are done: ./scripts/teardown.sh"
confirm "Build the whole environment now?" || exit 0

# ---------- 1. bootstrap: the state bucket (local state) ----------
tf bootstrap init -input=false
tf_apply bootstrap
bucket=$(tf bootstrap output -raw state_bucket_name)

# ---------- Switch infra and platform to the remote state ----------
remote_roots=(infra platform)
[ "$with_app" = true ] && remote_roots+=(app)
log "Remote state for ${remote_roots[*]} (bucket from the bootstrap output)"
for root in "${remote_roots[@]}"; do
  dir="$TF_DIR/$root"
  if [ -f "$dir/backend_override.tf" ]; then
    # Local mode is for plans only. If something was APPLIED in it, deleting the override would lose
    # that state and leave the resources orphaned in AWS: stop instead.
    if [ -f "$dir/terraform.tfstate" ] && [ "$(jq '.resources | length' "$dir/terraform.tfstate")" -gt 0 ]; then
      fail "$dir/terraform.tfstate has resources: something was applied in local mode. Destroy it there first."
    fi
    rm -f "$dir/backend_override.tf" "$dir/terraform.tfstate" "$dir/terraform.tfstate.backup"
    info "$root: local backend override removed"
  fi

  # backend.hcl is derived data (git-ignored): written here, not copied by hand
  cat > "$dir/backend.hcl" << EOF2
# Generated by scripts/apply-all.sh from the outputs of terraform/bootstrap (git-ignored).
bucket = "$bucket"
region = "$region"
EOF2
  tf "$root" init -input=false -reconfigure -backend-config=backend.hcl
done

# ---------- 2. infra: VPC, EKS, node group, access entries, add-ons, ECR, CI roles (~20 minutes) ----------
tf_apply infra
cluster=$(tf infra output -raw cluster_name)
info "elapsed: $(elapsed)"

platform_cluster=$(tfvar "$PLATFORM/terraform.tfvars" cluster_name)
[ "$platform_cluster" = "$cluster" ] \
  || fail "cluster_name in terraform/platform/terraform.tfvars ($platform_cluster) differs from the infra output ($cluster)"

log "kubectl for $cluster"
aws eks update-kubeconfig --name "$cluster" --region "$region" --alias "$cluster"
kubectl wait --for=condition=Ready nodes --all --timeout=10m

# ---------- 3. GitHub Actions (optional): the CI roles exist only now ----------
if command -v gh > /dev/null && confirm "Connect GitHub Actions now (scripts/github-ci-secrets.sh)?"; then
  "$SCRIPT_DIR/github-ci-secrets.sh"
fi

# ---------- 4. platform: LB controller, Karpenter, Envoy Gateway, gp3 ----------
tf_apply platform

log "Waiting for the platform components"
kubectl -n kube-system rollout status deployment/aws-load-balancer-controller --timeout=5m
if [ "$(tfvar_raw "$PLATFORM/terraform.tfvars" enable_karpenter)" = "true" ]; then
  kubectl -n kube-system rollout status deployment/karpenter --timeout=5m
fi
kubectl -n envoy-gateway-system rollout status deployment/envoy-gateway --timeout=5m

gateway=$(kubectl -n gateway get gateway -o jsonpath='{.items[0].metadata.name}')
kubectl -n gateway wait "gateway/$gateway" --for=condition=Programmed --timeout=10m
address=$(kubectl -n gateway get gateway "$gateway" -o jsonpath='{.status.addresses[0].value}')

# ---------- 5. app: the project's own AWS parts (only with terraform/app/terraform.tfvars) ----------
# After the platform, because it READS what the platform made: the cluster (data "aws_eks_cluster") and the
# Gateway's NLB (data "aws_lb", by the LB controller's tags). The NLB exists once the Gateway is Programmed.
# Argo CD is already running by now: the app's manifests in git that need this root (the ExternalSecrets need
# the External Secrets CRDs and the ClusterSecretStore) fail their first sync and succeed on a later one.
if [ "$with_app" = true ]; then
  app_cluster=$(tfvar "$APP/terraform.tfvars" cluster_name)
  [ "$app_cluster" = "$cluster" ] \
    || fail "cluster_name in terraform/app/terraform.tfvars ($app_cluster) differs from the infra output ($cluster)"
  info "the app root takes 20-30 minutes: RDS ~10, the CloudFront distribution and its VPC origin 10-15"
  tf_apply app
  info "elapsed: $(elapsed)"

  # The frontend deploy needs this root's outputs (its role, the bucket, the distribution):
  # github-ci-secrets.sh copies them to the production environment. Step 3 ran before this root existed.
  if command -v gh > /dev/null && confirm "Connect the frontend deploy to GitHub now (scripts/github-ci-secrets.sh again)?"; then
    "$SCRIPT_DIR/github-ci-secrets.sh"
  else
    info "later: ./scripts/github-ci-secrets.sh (once terraform/app is applied it also sets the deploy's values)"
  fi
fi

# ---------- 6. Summary ----------
log "Done in $(elapsed)"
kubectl get nodes -o wide
echo
echo "Pods that are not Running / Completed (should be empty):"
kubectl get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded
echo
if [ "$(gateway_scheme "$gateway")" = "internal" ]; then
  # An internal NLB has private addresses only: it answers only inside the VPC (the smoke test calls it from a pod)
  info "Gateway '$gateway': http://$address  (internal: reachable only inside the VPC)"
else
  info "Gateway '$gateway': http://$address  (DNS of a new NLB can take a few minutes)"
fi
# The optional stacks have no public endpoint: how to reach them (the commands are Terraform outputs)
if [ "$(tfvar_raw "$PLATFORM/terraform.tfvars" enable_observability)" = "true" ]; then
  info "Grafana: $(tf platform output -raw grafana_port_forward)   (user admin, password: terraform -chdir=terraform/platform output -raw grafana_admin_password)"
fi
if [ "$(tfvar_raw "$PLATFORM/terraform.tfvars" enable_gitops)" = "true" ]; then
  info "Argo CD: $(tf platform output -raw argocd_port_forward)   (user admin, password: $(tf platform output -raw argocd_admin_password_command))"
fi
if [ "$with_app" = true ]; then
  info "The app: $(tf app output -raw frontend_url)   (empty until the first frontend deploy, phase F)"
  info "First admin's password: aws secretsmanager get-secret-value --secret-id $(tf app output -raw app_secret_name) --query SecretString --output text | jq -r .ADMIN_PASSWORD"
fi
info "Next: ./scripts/smoke-test.sh, and at the end ./scripts/teardown.sh"
```

`scripts/teardown.sh`

```bash
#!/usr/bin/env bash
# ==========================================================================================
# Destroy the whole environment, including what is NOT in the Terraform state.
# The order matters: what a controller created must be deleted while that controller still runs.
#
#   1. GitHub CI off (CI_AWS_ENABLED=false, secrets deleted)
#   2. Argo CD applications deleted     -> (if GitOps is on) Argo CD deletes what it deployed, and cannot recreate it
#      project namespaces deleted       -> PVCs (EBS CSI deletes the volumes), LoadBalancer Services
#                                          and routes (the LB controller deletes the load balancers)
#  2b. terraform destroy app           -> (if the project's root has a state) the project's AWS parts, while
#                                          what they read still exists: the cluster, the Gateway's NLB (the VPC
#                                          origin), the VPC (RDS). After step 2, unlike the helpdesk project: with
#                                          GitOps the app's namespace is Argo CD's, so its Applications go first;
#                                          before step 4, which deletes the NLB. ~15-25 minutes
#   3. Karpenter NodePools deleted      -> wait until Karpenter has terminated its EC2 instances (md 13.4)
#   4. Gateways deleted                 -> Envoy removes its LoadBalancer Service, the LB controller deletes the
#                                          NLB AND its security groups: wait until all of them are gone
#   5. terraform destroy platform       -> the LB controller itself goes only now
#   6. leftover check                   -> load balancers / Karpenter instances / LB controller security groups
#                                          would block the VPC delete (security groups: deleted here)
#   7. terraform destroy infra
#   8. bootstrap: prevent_destroy switched off by a temporary override file, then destroy (bucket emptied)
#   9. local: kubeconfig entry removed, backend_override.tf copied back (local mode again, backend.hcl stays)
#  10. report: what still costs money (instances, volumes, NAT gateways, Elastic IPs, load balancers)
#
# ONE confirmation at the start (type the project name), then it runs on its own (~20-25 minutes, ~40-50 with the
# app root: RDS and the CloudFront VPC origin are slow to delete).
# Safe to run again after a failure: every step skips what is already gone.
#
# Usage:  ./scripts/teardown.sh
# ==========================================================================================
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

BOOTSTRAP="$TF_DIR/bootstrap"
# monitoring (phase 8): its PVCs are deleted when Terraform deletes the namespace, while the EBS CSI driver
# still runs; step 6 waits until their volumes are gone.
# argocd (phase 9): Terraform deletes it in step 5; its applications are deleted at the start of step 2.
# The same list (+ argocd) is the AppProject's deny list: terraform/platform/modules/gitops/apps.tf
# external-secrets: the app root's (terraform/app/external-secrets.tf); its own destroy removes it in step 2b.
KEEP_NAMESPACES="default kube-system kube-public kube-node-lease gateway envoy-gateway-system monitoring argocd external-secrets"
TEARDOWN_OVERRIDE="$BOOTSTRAP/zz_teardown_override.tf" # *_override.tf: git-ignored

require_tools terraform aws kubectl jq git
require_aws

project=$(tfvar "$BOOTSTRAP/terraform.tfvars" project_name)
owner=$(tfvar "$BOOTSTRAP/terraform.tfvars" owner)
region=$(tfvar "$BOOTSTRAP/terraform.tfvars" region)
account=$(aws sts get-caller-identity --query Account --output text)
cluster=$(tf infra output -raw cluster_name 2> /dev/null || echo "$project-eks") # infra main.tf: <project>-eks

# What the LB controller created for THIS cluster: it tags it elbv2.k8s.aws/cluster=<cluster>. Not the tagging
# API: that one still lists deleted resources for minutes, and a wait loop on it would never end.
lbc_load_balancers() {
  local arns
  # shellcheck disable=SC2016 # the backticks are a JMESPath literal, not a shell expansion
  arns=$(aws elbv2 describe-load-balancers --region "$region" \
    --query 'LoadBalancers[?starts_with(LoadBalancerName, `k8s-`)].LoadBalancerArn' --output text)
  [ -n "$arns" ] || return 0
  # shellcheck disable=SC2086 # one argument per ARN
  aws elbv2 describe-tags --region "$region" --resource-arns $arns \
    --query "TagDescriptions[?Tags[?Key=='elbv2.k8s.aws/cluster' && Value=='$cluster']].ResourceArn" --output text
}
lbc_security_groups() {
  aws ec2 describe-security-groups --region "$region" --filters "Name=tag:elbv2.k8s.aws/cluster,Values=$cluster" \
    --query 'SecurityGroups[].GroupId' --output text
}

log "Teardown of project '$project' in $region (cluster $cluster)"
warn "this deletes EVERYTHING: cluster, VPC, ECR images, the Terraform state bucket"
read -r -p "Type the project name to confirm: " answer
[ "$answer" = "$project" ] || fail "not confirmed: nothing was deleted"

# ---------- 1. GitHub CI off ----------
log "1. GitHub CI off"
if command -v gh > /dev/null && gh auth status > /dev/null 2>&1; then
  "$SCRIPT_DIR/github-ci-secrets.sh" --disable || warn "could not switch off CI: run ./scripts/github-ci-secrets.sh --disable later"
else
  warn "gh is not available: switch off CI later with ./scripts/github-ci-secrets.sh --disable"
fi

# The state bucket: every destroy below needs it (the app root's state too). Looked up once, here.
bucket_exists=false
if [ -f "$TF_DIR/infra/backend.hcl" ]; then
  bucket=$(tfvar "$TF_DIR/infra/backend.hcl" bucket)
  aws s3api head-bucket --bucket "$bucket" > /dev/null 2>&1 && bucket_exists=true
fi

cluster_exists=false
aws eks describe-cluster --name "$cluster" --region "$region" > /dev/null 2>&1 && cluster_exists=true

if [ "$cluster_exists" = true ]; then
  aws eks update-kubeconfig --name "$cluster" --region "$region" --alias "$cluster" > /dev/null

  # ---------- 2. Project namespaces: while the EBS CSI driver and the LB controller still run ----------
  log "2. Project namespaces (PVCs, load balancers, routes)"
  # GitOps (phase 9): Argo CD would recreate the namespaces deleted below (selfHeal), so its applications go first.
  # Deleting the ApplicationSet deletes its Applications; their finalizer makes Argo CD delete what they deployed.
  # This needs a RUNNING Argo CD: after step 5 nobody could remove the finalizers.
  if kubectl get crd applicationsets.argoproj.io > /dev/null 2>&1; then
    info "Argo CD: deleting the ApplicationSets and Applications (and what they deployed)"
    kubectl delete applicationsets.argoproj.io --all --all-namespaces --wait=false
    kubectl delete applications.argoproj.io --all --all-namespaces --wait=false # also any made by hand
    # Normally gone in seconds. One that stays has a finalizer Argo CD does not act on (live test 2: the name
    # from before Argo CD 3 is ignored, the Application stays "Deleting" forever). Its finalizers are removed:
    # the namespaces below are deleted anyway, together with what the Application deployed.
    if ! kubectl wait applications.argoproj.io --all --all-namespaces --for=delete --timeout=3m > /dev/null 2>&1; then
      for app in $(kubectl get applications.argoproj.io --all-namespaces -o jsonpath='{range .items[*]}{.metadata.namespace}/{.metadata.name}{" "}{end}'); do
        warn "Argo CD did not delete the Application $app in 3 minutes: removing its finalizers (check the finalizer name, notes: live test 2)"
        kubectl -n "${app%%/*}" patch applications.argoproj.io "${app#*/}" --type merge -p '{"metadata":{"finalizers":null}}'
      done
    fi
  fi
  for ns in $(kubectl get namespaces -o jsonpath='{.items[*].metadata.name}'); do
    [[ " $KEEP_NAMESPACES " == *" $ns "* ]] && continue
    info "deleting namespace $ns"
    kubectl delete namespace "$ns" --timeout=10m
  done
  # The default namespace is kept, but its PVCs and LoadBalancer Services go too
  kubectl -n default delete pvc --all --timeout=5m
  for svc in $(kubectl -n default get services -o jsonpath='{range .items[?(@.spec.type=="LoadBalancer")]}{.metadata.name}{" "}{end}'); do
    kubectl -n default delete service "$svc" --timeout=5m
  done

  # ---------- 2b. app: the project's own AWS parts, before anything they read is deleted ----------
  # The app root READS the cluster, the Gateway's NLB and the VPC (data sources), and builds on them: RDS in the
  # private subnets, a CloudFront VPC origin on the NLB, an ingress rule on the cluster security group, Pod
  # Identity associations, the External Secrets operator. So it goes before the Gateways (step 4):
  #   - its data sources must still find the cluster and the NLB, or its destroy cannot even plan;
  #   - RDS and the CloudFront VPC origin's network interfaces would block the VPC delete (step 7);
  #   - a VPC origin pointing at a deleted NLB is a CloudFront error we never want to debug.
  app_has_state=false
  if [ -f "$TF_DIR/app/backend.hcl" ] && [ "$bucket_exists" = true ]; then
    tf app init -input=false -reconfigure -backend-config=backend.hcl > /dev/null
    [ -n "$(tf app state list 2> /dev/null)" ] && app_has_state=true
  fi
  if [ "$app_has_state" = true ]; then
    log "2b. terraform destroy: app (RDS, CloudFront and its VPC origin, SQS, secrets, roles, External Secrets)"
    tf app destroy -input=false -auto-approve
  else
    log "2b. app: no state (or no app root), skipped"
  fi

  # ---------- 3. Karpenter: its nodes are not in the state ----------
  if kubectl get nodepools > /dev/null 2>&1; then
    log "3. Karpenter: NodePools deleted, waiting for its EC2 instances to terminate"
    kubectl delete nodepools --all --timeout=10m
  else
    log "3. Karpenter: not installed, skipped"
  fi

  # ---------- 4. Gateways: while the LB controller still runs ----------
  # Live test 2026-12-14: the platform destroy removed the LB controller right after the NLB, before it had
  # deleted the NLB's security groups. They stayed in the VPC, and the VPC delete waited until they were
  # deleted by hand. Deleting the Gateway (not the Service: Envoy would recreate it) lets the controllers
  # clean up in order: Envoy deletes its LoadBalancer Service, the LB controller the NLB and the security groups.
  if kubectl get crd gateways.gateway.networking.k8s.io > /dev/null 2>&1; then
    log "4. Gateways deleted, waiting for the LB controller to delete the load balancers and security groups"
    kubectl delete gateways.gateway.networking.k8s.io --all --all-namespaces --timeout=5m
    for _ in $(seq 1 40); do # up to 10 minutes: the NLB's network interfaces are released slowly
      [ -z "$(lbc_load_balancers)$(lbc_security_groups)" ] && break
      sleep 15
    done
  else
    log "4. Gateway API not installed, skipped"
  fi
else
  # Without the cluster the app root's data sources cannot plan a destroy; its RDS and VPC origin would then
  # block the VPC delete. Stop here instead of failing 20 minutes later in step 7.
  if [ -f "$TF_DIR/app/backend.hcl" ] && [ "$bucket_exists" = true ]; then
    tf app init -input=false -reconfigure -backend-config=backend.hcl > /dev/null
    [ -z "$(tf app state list 2> /dev/null)" ] \
      || fail "terraform/app still has resources, but the cluster is gone: its data sources cannot plan a destroy (delete them by hand: RDS, CloudFront, then run this again)"
  fi
  log "2-4. Cluster $cluster not found: in-cluster cleanup skipped"
fi

karpenter_instances() { # running or starting Karpenter instances of this cluster
  aws ec2 describe-instances --region "$region" \
    --filters "Name=tag-key,Values=karpenter.sh/nodepool" \
              "Name=tag:kubernetes.io/cluster/$cluster,Values=owned" \
              "Name=instance-state-name,Values=pending,running,stopping,shutting-down" \
    --query 'Reservations[].Instances[].InstanceId' --output text
}
for _ in $(seq 1 40); do # up to 10 minutes
  [ -z "$(karpenter_instances)" ] && break
  sleep 15
done

# ---------- 5. platform ----------
if [ "$cluster_exists" = true ] && [ "$bucket_exists" = true ]; then
  log "5. terraform destroy: platform"
  tf platform init -input=false -reconfigure -backend-config=backend.hcl > /dev/null
  tf platform destroy -input=false -auto-approve
else
  log "5. platform: cluster or state bucket not found, skipped"
fi

# ---------- 6. Leftovers that would block the VPC delete ----------
log "6. Leftover check"
lbs=$(lbc_load_balancers)
[ -z "$lbs" ] || fail "load balancers of the LB controller are still there (delete them, then run this again): $lbs"
instances=$(karpenter_instances)
[ -z "$instances" ] || fail "Karpenter instances are still running (terminate them, then run this again): $instances"
# Only OUR volumes (the EBS CSI driver puts Project and Owner on them, see the addon settings), so in a
# shared AWS account nobody else's volumes are listed
# The EBS CSI driver deletes a volume a few seconds AFTER its PVC is gone (e.g. Prometheus and Loki, when
# Terraform deleted the monitoring namespace): wait for that, so only real leftovers are reported
volumes=""
for _ in $(seq 1 12); do # up to 3 minutes
  volumes=$(aws ec2 describe-volumes --region "$region" \
    --filters "Name=tag:Project,Values=$project" "Name=tag:Owner,Values=$owner" "Name=status,Values=available,deleting" \
    --query 'Volumes[].VolumeId' --output text)
  [ -z "$volumes" ] && break
  sleep 15
done
[ -z "$volumes" ] || warn "unattached volumes of $project (billed, check and delete them): $volumes"
info "no load balancers, no Karpenter instances"

# Security groups of the LB controller: normally gone after step 4. After an interrupted run (or if the
# controller was already gone) we delete them: the tag says they belong to THIS cluster, nobody else's.
# A security group can be deleted only when no network interface uses it any more: retry for a while.
for sg in $(lbc_security_groups); do
  for _ in $(seq 1 20); do # up to 5 minutes per security group
    aws ec2 delete-security-group --region "$region" --group-id "$sg" > /dev/null 2>&1 && break
    sleep 15
  done
done
sgs=$(lbc_security_groups)
[ -z "$sgs" ] || fail "security groups of the LB controller are still in use, the VPC cannot be deleted: $sgs"
info "no security groups of the LB controller"

# ---------- 7. infra ----------
if [ "$bucket_exists" = true ]; then
  log "7. terraform destroy: infra (~15 minutes)"
  tf infra init -input=false -reconfigure -backend-config=backend.hcl > /dev/null
  tf infra destroy -input=false -auto-approve
else
  log "7. infra: state bucket not found, skipped"
fi

# ---------- 8. bootstrap: the state bucket ----------
# prevent_destroy cannot take a variable, and the code must not be edited. An override file can change
# lifecycle arguments, so a temporary one turns the protection off and lets Terraform empty the bucket
# (force_destroy deletes every object VERSION too). The trap removes it even if a step fails.
tf bootstrap init -input=false > /dev/null
if tf bootstrap state list 2> /dev/null | grep -qx 'aws_s3_bucket.tfstate'; then
  log "8. terraform destroy: bootstrap (state bucket)"
  # shellcheck disable=SC2064 # expand the path now
  trap "rm -f '$TEARDOWN_OVERRIDE'" EXIT
  cat > "$TEARDOWN_OVERRIDE" << 'EOF2'
# Temporary, written and deleted by scripts/teardown.sh: allows destroying the state bucket.
resource "aws_s3_bucket" "tfstate" {
  force_destroy = true
  lifecycle {
    prevent_destroy = false
  }
}
EOF2
  tf bootstrap apply -input=false -auto-approve -target=aws_s3_bucket.tfstate # force_destroy into the state
  tf bootstrap destroy -input=false -auto-approve
  rm -f "$TEARDOWN_OVERRIDE"
else
  log "8. bootstrap: no state bucket in the state, skipped"
fi

# ---------- 9. Local files ----------
log "9. Local files"
cluster_arn="arn:aws:eks:$region:$account:cluster/$cluster"
kubectl config delete-context "$cluster" > /dev/null 2>&1 || true
kubectl config delete-cluster "$cluster_arn" > /dev/null 2>&1 || true
kubectl config delete-user "$cluster_arn" > /dev/null 2>&1 || true
info "kubeconfig entries of $cluster removed"
for root in infra platform app; do
  [ -f "$TF_DIR/$root/backend_override.tf.example" ] || continue # app: only in a project repository
  cp "$TF_DIR/$root/backend_override.tf.example" "$TF_DIR/$root/backend_override.tf"
done
info "backend_override.tf copied back (infra, platform, app if it exists): local mode (plans only)."
info "backend.hcl stays: the bucket name is deterministic, the next apply-all.sh creates the same bucket."
info "Before a local plan: terraform init -reconfigure (in terraform/infra or terraform/platform)."

# ---------- 10. Report: what would still cost money ----------
# Exact checks first (the tagging API below lags: it still lists resources deleted minutes ago).
# EC2 instances by eks:cluster-name too: EKS puts it on every node, so they are found even without our tags.
log "10. What still costs money in $region"
leftovers=0
report() { # report <what> <ids>
  # Empty, or "None": the AWS CLI's text output for a query that found nothing (a list that is absent). Both mean
  # "nothing left" (the helpdesk project's live test warned about "None").
  if [ -z "$2" ] || [ "$2" = "None" ]; then return 0; fi
  warn "$1 still there: $2"
  leftovers=1
}
active='Name=instance-state-name,Values=pending,running,stopping,stopped,shutting-down'
report "EC2 instances (Project tag)" "$(aws ec2 describe-instances --region "$region" --filters "Name=tag:Project,Values=$project" "$active" \
  --query 'Reservations[].Instances[].InstanceId' --output text)"
report "EC2 instances (eks:cluster-name)" "$(aws ec2 describe-instances --region "$region" --filters "Name=tag:eks:cluster-name,Values=$cluster" "$active" \
  --query 'Reservations[].Instances[].InstanceId' --output text)"
report "EBS volumes" "$(aws ec2 describe-volumes --region "$region" --filters "Name=tag:Project,Values=$project" \
  --query 'Volumes[].VolumeId' --output text)"
report "NAT gateways" "$(aws ec2 describe-nat-gateways --region "$region" --filter "Name=tag:Project,Values=$project" \
  "Name=state,Values=pending,available,deleting" --query 'NatGateways[].NatGatewayId' --output text)"
report "Elastic IPs" "$(aws ec2 describe-addresses --region "$region" --filters "Name=tag:Project,Values=$project" \
  --query 'Addresses[].AllocationId' --output text)"
report "load balancers" "$(lbc_load_balancers)"
# The app root's parts, by their names (terraform/app: <project>-db, <project>-feedback..., "<project>: ..." comment)
report "RDS instances" "$(aws rds describe-db-instances --region "$region" \
  --query "DBInstances[?starts_with(DBInstanceIdentifier, '$project-')].DBInstanceIdentifier" --output text)"
report "CloudFront distributions" "$(aws cloudfront list-distributions \
  --query "DistributionList.Items[?starts_with(Comment, '$project:')].Id" --output text)"
report "SQS queues" "$(aws sqs list-queues --region "$region" --queue-name-prefix "$project-" --query 'QueueUrls' --output text)"
report "Secrets Manager secrets" "$(aws secretsmanager list-secrets --region "$region" \
  --filters "Key=name,Values=$project/" --query 'SecretList[].Name' --output text)"
report "EKS cluster" "$(aws eks list-clusters --region "$region" --query "clusters[?@=='$cluster']" --output text)"
[ "$leftovers" = 0 ] && info "nothing that costs money"

# The cost guardian's own resources (Component=cost-guardian) are left out: they stay on purpose
left=$(aws resourcegroupstaggingapi get-resources --region "$region" \
  --tag-filters "Key=Project,Values=$project" "Key=Owner,Values=$owner" --output json \
  | jq -r '.ResourceTagMappingList[] | select(any(.Tags[]; .Key == "Component" and .Value == "cost-guardian") | not) | .ResourceARN')
if [ -n "$left" ]; then
  # Usually deleted ones: the tagging API forgets them only after a while (up to an hour)
  info "the tagging API still lists $(wc -l <<< "$left") resource(s) (usually already deleted, checked above):"
  while IFS= read -r arn; do info "    $arn"; done <<< "$left"
fi
if cost_guardian_installed; then
  info "the cost guardian still runs (a few cents a month); done for longer? ./scripts/cost-guardian.sh destroy"
fi
log "Teardown done in $(elapsed)"
```

`scripts/github-ci-secrets.sh`

```bash
#!/usr/bin/env bash
# ==========================================================================================
# Connect GitHub Actions to the AWS environment (or disconnect it).
# Run it AFTER the first local infra apply: the CI roles are created by that apply (md 10.2).
# Idempotent: run it again after a change in terraform/infra/terraform.tfvars, the secret is a COPY.
# Needs: gh (admin on the repo), terraform (infra and bootstrap initialized), jq.
#
# Usage:
#   ./scripts/github-ci-secrets.sh             # set the secrets, then CI_AWS_ENABLED=true
#   ./scripts/github-ci-secrets.sh --disable   # CI_AWS_ENABLED=false, delete the secrets (teardown.sh calls it)
#
#   Repository secrets (jobs WITHOUT an environment, the OIDC sub must stay ...:pull_request / ...:ref:...):
#     AWS_ROLE_PLAN_ARN, AWS_ROLE_ECR_PUSH_ARN, STATE_BUCKET, INFRA_TFVARS
#   Environment secrets of `production` (only the approved apply job can read them):
#     AWS_ROLE_APPLY_ARN, STATE_BUCKET, INFRA_TFVARS
#   Repository variables: INFRA_TFVARS_SHA256 (the hash of the uploaded tfvars), CI_AWS_ENABLED
#   The frontend deploy (only once terraform/app is applied: run this script again after it; apply-all.sh offers it):
#     environment secrets of `production`: AWS_ROLE_FRONTEND_ARN, FRONTEND_BUCKET
#     environment variable of `production`: CLOUDFRONT_DISTRIBUTION_ID
#   No backend deploy values, unlike the helpdesk project: Argo CD deploys the backend from git.
# ==========================================================================================
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

ENVIRONMENT="production"
REPO_SECRETS=(AWS_ROLE_PLAN_ARN AWS_ROLE_ECR_PUSH_ARN STATE_BUCKET INFRA_TFVARS)
ENV_SECRETS=(AWS_ROLE_APPLY_ARN STATE_BUCKET INFRA_TFVARS)
# The frontend deploy (phase F): environment-level, so only the approved deploy job reads them
APP_ENV_SECRETS=(AWS_ROLE_FRONTEND_ARN FRONTEND_BUCKET)
APP_ENV_VARIABLES=(CLOUDFRONT_DISTRIBUTION_ID)

require_tools gh jq git terraform
require_gh
REPO=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
echo "Repository: $REPO"

# ---------- --disable ----------
if [ "${1:-}" = "--disable" ]; then
  log "CI_AWS_ENABLED=false: the AWS jobs are skipped from now on"
  gh variable set CI_AWS_ENABLED --repo "$REPO" --body false

  log "Deleting the CI secrets (after a teardown the ARNs and the bucket do not exist any more)"
  for secret in "${REPO_SECRETS[@]}"; do
    if gh secret delete "$secret" --repo "$REPO" 2> /dev/null; then
      info "deleted $secret"
    else
      info "$secret: was not set"
    fi
  done
  for secret in "${ENV_SECRETS[@]}"; do
    if gh secret delete "$secret" --env "$ENVIRONMENT" --repo "$REPO" 2> /dev/null; then
      info "deleted $secret ($ENVIRONMENT)"
    else
      info "$secret ($ENVIRONMENT): was not set"
    fi
  done
  for secret in "${APP_ENV_SECRETS[@]}"; do
    gh secret delete "$secret" --env "$ENVIRONMENT" --repo "$REPO" 2> /dev/null && info "deleted $secret ($ENVIRONMENT)" || true
  done
  for variable in "${APP_ENV_VARIABLES[@]}"; do
    gh variable delete "$variable" --env "$ENVIRONMENT" --repo "$REPO" 2> /dev/null \
      && info "deleted $variable ($ENVIRONMENT)" || true
  done
  gh variable delete INFRA_TFVARS_SHA256 --repo "$REPO" 2> /dev/null && info "deleted INFRA_TFVARS_SHA256" || true
  exit 0
fi
[ $# -eq 0 ] || fail "unknown argument: $1 (only --disable is allowed)"

# ---------- Read the values (from the Terraform state and the local tfvars) ----------
log "Reading the CI role ARNs (terraform/infra output) and the state bucket (terraform/bootstrap output)"
roles=$(tf infra output -json ci_role_arns 2> /dev/null) || fail "no ci_role_arns output: apply terraform/infra first"
plan_arn=$(jq -r '.plan' <<< "$roles")
apply_arn=$(jq -r '.apply' <<< "$roles")
ecr_push_arn=$(jq -r '."ecr-push"' <<< "$roles")
for arn in "$plan_arn" "$apply_arn" "$ecr_push_arn"; do
  [[ "$arn" == arn:aws:iam::* ]] || fail "unexpected role ARN in ci_role_arns: $arn"
done

bucket=$(tf bootstrap output -raw state_bucket_name 2> /dev/null) || fail "no state_bucket_name output: apply terraform/bootstrap first"
tfvars="$INFRA_TFVARS_FILE"
[ -f "$tfvars" ] || fail "$tfvars not found"
info "roles: plan, apply, ecr-push; bucket and tfvars found (values are not printed)"

# ---------- Set them ----------
log "Repository secrets: $(IFS=' '; echo "${REPO_SECRETS[*]}")"
gh secret set AWS_ROLE_PLAN_ARN     --repo "$REPO" --body "$plan_arn"
gh secret set AWS_ROLE_ECR_PUSH_ARN --repo "$REPO" --body "$ecr_push_arn"
gh secret set STATE_BUCKET          --repo "$REPO" --body "$bucket"
gh secret set INFRA_TFVARS          --repo "$REPO" < "$tfvars" # the whole file, from stdin

log "Environment secrets of '$ENVIRONMENT': $(IFS=' '; echo "${ENV_SECRETS[*]}")"
gh secret set AWS_ROLE_APPLY_ARN --env "$ENVIRONMENT" --repo "$REPO" --body "$apply_arn"
gh secret set STATE_BUCKET       --env "$ENVIRONMENT" --repo "$REPO" --body "$bucket"
gh secret set INFRA_TFVARS       --env "$ENVIRONMENT" --repo "$REPO" < "$tfvars"

# The hash of the uploaded file: scripts compare it with the local file (check_ci_tfvars_copy in common.sh)
gh variable set INFRA_TFVARS_SHA256 --repo "$REPO" --body "$(tfvars_hash)"

# ---------- The frontend deploy: only if terraform/app has been applied (its outputs exist) ----------
# The values change with every build of the lab (a new role ARN, bucket, distribution), so they are copied
# again every time, like the infra ones.
if app_outputs=$(tf app output -json 2> /dev/null) && [ -n "$(jq -r '.github_frontend_role_arn.value // empty' <<< "$app_outputs")" ]; then
  app_output() { jq -r --arg name "$1" '.[$name].value' <<< "$app_outputs"; }
  log "The frontend deploy (terraform/app outputs): secrets and a variable of '$ENVIRONMENT'"
  gh secret set AWS_ROLE_FRONTEND_ARN --env "$ENVIRONMENT" --repo "$REPO" --body "$(app_output github_frontend_role_arn)"
  gh secret set FRONTEND_BUCKET       --env "$ENVIRONMENT" --repo "$REPO" --body "$(app_output frontend_bucket_name)"
  gh variable set CLOUDFRONT_DISTRIBUTION_ID --env "$ENVIRONMENT" --repo "$REPO" \
    --body "$(app_output cloudfront_distribution_id)"
else
  info "terraform/app has no outputs (not applied yet): the frontend deploy gets its values when this script runs after it"
fi

# Last: the switch. If anything above failed, the AWS jobs stay off.
log "CI_AWS_ENABLED=true: the AWS jobs run from now on"
gh variable set CI_AWS_ENABLED --repo "$REPO" --body true

# ---------- Result (names only: secret values can never be read back) ----------
log "Result"
echo "Repository secrets:";          gh secret list --repo "$REPO"
echo "Environment secrets ($ENVIRONMENT):"; gh secret list --env "$ENVIRONMENT" --repo "$REPO"
echo "Variables:";                   gh variable list --repo "$REPO"
echo "Environment variables ($ENVIRONMENT):"; gh variable list --env "$ENVIRONMENT" --repo "$REPO"
```

`scripts/cost-estimate.sh`

```bash
#!/usr/bin/env bash
# ==========================================================================================
# What the environment costs while it runs, from the switches in the tfvars: before a build, or to compare settings.
# apply-all.sh shows it before it asks. Nothing is created, AWS is not asked: the prices are below.
#
# Prices: eu-west-1, measured from the bill of live test 2 (Cost Explorer by usage type, 2026-12-17):
# cost / quantity for each usage type. Spot: what was paid that day (it moves a little every hour).
# The database (terraform/app/, if its tfvars exist): AWS list prices, not yet measured on a bill.
# Not counted: your apps' traffic, data to the internet, CloudWatch logs (the control plane logs fit in the free tier).
#
# Usage:  ./scripts/cost-estimate.sh                  the platform as the tfvars describe it
#         ./scripts/cost-estimate.sh --app-nodes 2    plus 2 Karpenter nodes for the project's own apps
# ==========================================================================================
source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

app_nodes=0
while [ $# -gt 0 ]; do
  case "$1" in
    --app-nodes) app_nodes="${2:-}"; shift 2 ;;
    -h | --help) sed -n '3,11p' "$0" | cut -c3-; exit 0 ;;
    *) fail "unknown argument: $1 (see --help)" ;;
  esac
done
[[ "$app_nodes" =~ ^[0-9]+$ ]] || fail "--app-nodes needs a whole number"

# ---------- Prices (USD, eu-west-1) and sizes ----------
PRICE_EKS_HOUR=0.10         # EKS-Hours:perCluster
PRICE_SYSTEM_NODE_HOUR=0.0456 # BoxUsage:t3.medium (the system node group, on-demand)
PRICE_NAT_HOUR=0.048        # NatGateway-Hours (a started hour is billed in full)
PRICE_NAT_GB=0.048          # NatGateway-Bytes
PRICE_IPV4_HOUR=0.005       # PublicIPv4:InUseAddress: every NAT gateway, a public NLB in every zone (not an internal one)
PRICE_NLB_HOUR=0.0252       # LoadBalancerUsage (an idle NLB uses no LCUs)
PRICE_GP3_GB_MONTH=0.088    # EBS:VolumeUsage.gp3
PRICE_SPOT_NODE_HOUR=0.034  # SpotUsage: c5.large 0.040, t8i.medium 0.028 (what Karpenter picked)
NODE_DISK_GB=24             # Bottlerocket: ~4 GB OS + 20 GB data volume per node
HOURS_PER_MONTH=730
PRICE_DB_MICRO_HOUR=0.018   # list price: RDS MySQL db.t4g.micro, Single-AZ
PRICE_DB_GP3_GB_MONTH=0.127 # list price: RDS gp3 storage (backups up to the database's size are free)
PRICE_SECRET_MONTH=0.40     # list price: one Secrets Manager secret (3: the database, the app's, the worker's)
BUILD_NAT_GB="4-9"          # images pulled through the NAT per build (live test 2: 9.1 GB, with node replacements)

INFRA_VARS="$TF_DIR/infra/terraform.tfvars"
PLATFORM_VARS="$TF_DIR/platform/terraform.tfvars"
APP_VARS="$TF_DIR/app/terraform.tfvars" # optional: a project's own root (the database)
for file in "$INFRA_VARS" "$PLATFORM_VARS"; do
  [ -f "$file" ] || fail "$file not found: copy terraform.tfvars.example and fill it in"
done

# ---------- The switches ----------
region=$(tfvar "$INFRA_VARS" region)
az_count=$(tfvar_raw "$INFRA_VARS" az_count)
single_nat=$(tfvar_raw "$INFRA_VARS" single_nat_gateway)
system_nodes=$(tfvar_raw "$INFRA_VARS" desired_size)
system_type=$(grep -oE 'instance_types[[:space:]]*=[[:space:]]*\[[^]]*\]' "$INFRA_VARS" | grep -oE '"[^"]+"' | head -n 1 | tr -d '"')
karpenter=$(tfvar_raw "$PLATFORM_VARS" enable_karpenter)
observability=$(tfvar_raw "$PLATFORM_VARS" enable_observability)
gitops=$(tfvar_raw "$PLATFORM_VARS" enable_gitops)
prometheus_gi=$(tfvar_raw "$PLATFORM_VARS" prometheus_volume_gi)
# gateway.scheme: an internal NLB gets no public IPv4 (a project that reaches it through CloudFront's VPC origin)
gateway_internal=false
grep -Eq '^[[:space:]]*scheme[[:space:]]*=[[:space:]]*"internal"' "$PLATFORM_VARS" && gateway_internal=true
loki_gi=$(tfvar_raw "$PLATFORM_VARS" loki_volume_gi)
db_class="" db_gb=0
if [ -f "$APP_VARS" ]; then
  db_class=$(tfvar "$APP_VARS" db_instance_class)
  db_gb=$(tfvar_raw "$APP_VARS" db_allocated_storage_gb)
fi

[ "$single_nat" = "true" ] && nat_count=1 || nat_count=${az_count:-3}
[ "$karpenter" = "true" ] || app_nodes=0 # without Karpenter the apps run on the system nodes
[ "$region" = "eu-west-1" ] || warn "the prices are from eu-west-1; $region differs a little (usually by a few percent)"
[ -z "$db_class" ] || [ "$db_class" = "db.t4g.micro" ] || warn "the database price is for db.t4g.micro, the tfvars ask for $db_class"
[ "${system_type:-t3.medium}" = "t3.medium" ] || warn "the price is for t3.medium system nodes, the tfvars ask for $system_type"

# The optional stacks run on Karpenter nodes (spot). By their requests (CPU, memory, max 17 pods per medium node):
# one stack fits on one node, the two together need two (live test 2: c5.large + t8i.medium).
stack_nodes=0
[ "$observability" = "true" ] && stack_nodes=$((stack_nodes + 1))
[ "$gitops" = "true" ] && stack_nodes=$((stack_nodes + 1))
volumes_gi=0
[ "$observability" = "true" ] && volumes_gi=$(( ${prometheus_gi:-10} + ${loki_gi:-10} ))

# ---------- The estimate ----------
# Each line: label, USD per hour; awk does the decimals (bash has none)
awk -v nodes="${system_nodes:-2}" -v zones="${az_count:-3}" -v nat="$nat_count" -v stack="$stack_nodes" -v apps="$app_nodes" \
  -v vol="$volumes_gi" -v internal="$gateway_internal" -v obs="$observability" -v gitops="$gitops" -v karpenter="$karpenter" \
  -v eks="$PRICE_EKS_HOUR" -v sys="$PRICE_SYSTEM_NODE_HOUR" -v nath="$PRICE_NAT_HOUR" -v natgb="$PRICE_NAT_GB" \
  -v ip="$PRICE_IPV4_HOUR" -v nlb="$PRICE_NLB_HOUR" -v gp3="$PRICE_GP3_GB_MONTH" -v spot="$PRICE_SPOT_NODE_HOUR" \
  -v disk="$NODE_DISK_GB" -v month="$HOURS_PER_MONTH" -v build="$BUILD_NAT_GB" \
  -v db_class="$db_class" -v db_gb="${db_gb:-20}" -v dbh="$PRICE_DB_MICRO_HOUR" -v dbgp3="$PRICE_DB_GP3_GB_MONTH" \
  -v secret="$PRICE_SECRET_MONTH" '
function line(label, usd) { printf "    %-52s %6.3f USD/h\n", label, usd; total += usd }
BEGIN {
  gb_hour = gp3 / month                     # one GB of gp3 for one hour
  line("EKS control plane", eks)
  line(sprintf("system nodes: %d x t3.medium + disks", nodes), nodes * (sys + disk * gb_hour))
  if (internal == "true") line("Gateway: internal NLB (no public IPv4)", nlb)
  else line(sprintf("Gateway: NLB + %d public IPv4 (one per zone)", zones), nlb + zones * ip)
  line(sprintf("NAT gateways: %d (+ their public IPv4)", nat), nat * (nath + ip))
  if (karpenter == "true") {
    label = "Karpenter: no nodes without a workload"
    if (stack > 0) label = sprintf("Karpenter: %d spot node(s) for %s", stack, \
      (obs == "true" && gitops == "true") ? "observability + GitOps" : (obs == "true" ? "observability" : "GitOps"))
    line(label, stack * (spot + disk * gb_hour))
  }
  if (vol > 0) line(sprintf("observability volumes: %d GB gp3", vol), vol * gb_hour)
  if (db_class != "") line(sprintf("database: RDS %s, %d GB gp3, 3 secrets", db_class, db_gb), \
    dbh + db_gb * dbgp3 / month + 3 * secret / month)
  if (apps > 0) line(sprintf("your apps: %d spot node(s) (--app-nodes)", apps), apps * (spot + disk * gb_hour))
  printf "    %-52s %6.3f USD/h\n", "TOTAL while it runs", total
  printf "    %-52s %6.2f USD\n", "left running for a day", total * 24
  split(build, gb, "-")
  printf "    %-52s %.2f-%.2f USD\n", "once per build: images via the NAT (" build " GB)", gb[1] * natgb, gb[2] * natgb
}'
```

`scripts/lib/common.sh`

```bash
# shellcheck shell=bash
# ==========================================================================================
# Shared helpers for scripts/*.sh. Not run on its own: every script loads it with
#   source "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"
# Loading it also turns on strict mode in the calling script.
# ==========================================================================================

# Scripts only, never your terminal: sourced there, strict mode would stay on in the shell, and the first failing
# command would close the whole terminal (it happened in the helpdesk project's live test). For one helper by hand,
# use a subshell: bash -c 'source scripts/lib/common.sh && tfvar_raw terraform/infra/terraform.tfvars az_count'
if [[ $- == *i* ]]; then
  printf 'scripts/lib/common.sh is for scripts, not an interactive shell. Use a subshell, e.g.\n' >&2
  printf "  bash -c 'source scripts/lib/common.sh && tfvar_raw terraform/infra/terraform.tfvars az_count'\n" >&2
  return 1
fi

set -euo pipefail # stop at the first error, unset variable or failing pipe: never half-done silently

REPO_ROOT=$(git rev-parse --show-toplevel)
TF_DIR="$REPO_ROOT/terraform"
SCRIPT_DIR="$REPO_ROOT/scripts"
export REPO_ROOT TF_DIR SCRIPT_DIR

# ---------- Output ----------
log()  { printf '\n==> %s\n' "$*"; }
info() { printf '    %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# Time since the script started (bash counts SECONDS by itself)
SECONDS=0
elapsed() { printf '%dm%02ds' $((SECONDS / 60)) $((SECONDS % 60)); }

# ---------- Checks ----------
# require_tools terraform aws kubectl ...: stop if one is missing
require_tools() {
  local tool
  for tool in "$@"; do
    command -v "$tool" > /dev/null || fail "$tool is not installed"
  done
}
require_aws() { aws sts get-caller-identity > /dev/null 2>&1 || fail "the AWS CLI is not logged in (aws sts get-caller-identity failed)"; }
require_gh()  { gh auth status > /dev/null 2>&1 || fail "gh is not logged in: run gh auth login"; }

# confirm "Question?": 0 (true) only for y / yes, so a plain Enter means NO
confirm() {
  local answer
  read -r -p "$1 [y/N] " answer
  [[ "$answer" =~ ^[Yy]([Ee][Ss])?$ ]]
}

# ---------- tfvars ----------
# tfvar <file> <name>: the value of a top-level STRING variable:  region = "eu-west-1"  ->  eu-west-1
tfvar() {
  sed -nE "s/^[[:space:]]*$2[[:space:]]*=[[:space:]]*\"([^\"]*)\".*/\1/p" "$1" | head -n 1
}
# tfvar_raw <file> <name>: a value without quotes (bool, number):  enable_karpenter = true  ->  true
tfvar_raw() {
  sed -nE "s/^[[:space:]]*$2[[:space:]]*=[[:space:]]*([^#[:space:]]+).*/\1/p" "$1" | head -n 1
}

# ---------- Terraform ----------
# tf <root> <args...>: terraform in terraform/<root>, from anywhere
tf() { terraform -chdir="$TF_DIR/$1" "${@:2}"; }

# cost_guardian_installed: true if the cost guardian's LOCAL state has resources (cost-guardian.sh apply on this
# machine). It does not ask AWS: installed from another machine, or deleted in the console, it is wrong.
cost_guardian_installed() {
  jq -e '(.resources // []) | length > 0' "$TF_DIR/account/terraform.tfstate" > /dev/null 2>&1
}

# tf_apply <root>: plan to a file, show it, ask, then apply EXACTLY that plan (no auto-approve)
tf_apply() {
  local root=$1 code
  log "terraform plan: $root"
  set +e
  tf "$root" plan -input=false -detailed-exitcode -out=tfplan
  code=$?
  set -e
  case $code in
    0) info "$root: no changes"; rm -f "$TF_DIR/$root/tfplan"; return 0 ;;
    2) ;; # there are changes
    *) fail "terraform plan failed in $root" ;;
  esac
  confirm "Apply this plan to $root?" || fail "stopped by you: nothing was applied in $root"
  tf "$root" apply -input=false tfplan
  rm -f "$TF_DIR/$root/tfplan"
}

# ---------- The CI copy of the infra tfvars ----------
# github-ci-secrets.sh uploads terraform/infra/terraform.tfvars as the INFRA_TFVARS secret: a COPY.
# Next to it, it stores the file's SHA-256 in the INFRA_TFVARS_SHA256 repository variable (a secret can
# never be read back, a hash can be compared). The hash is not reversible: the file is long.
INFRA_TFVARS_FILE="$TF_DIR/infra/terraform.tfvars"

tfvars_hash() { sha256sum "$INFRA_TFVARS_FILE" | cut -d ' ' -f 1; }

# gh_variable <name>: a repository variable's value, empty if it is not set
gh_variable() { gh variable list --json name,value --jq ".[] | select(.name == \"$1\") | .value"; }

# check_ci_tfvars_copy: if CI is connected, warn when its copy of the tfvars is older than the local file.
# Only a warning: updating the copy stays a deliberate step (./scripts/github-ci-secrets.sh).
check_ci_tfvars_copy() {
  if ! command -v gh > /dev/null || ! gh auth status > /dev/null 2>&1; then
    info "gh is not available: the CI copy of the tfvars is not checked"
    return 0
  fi
  if [ "$(gh_variable CI_AWS_ENABLED)" != "true" ]; then
    info "GitHub CI is not connected (CI_AWS_ENABLED is not true): nothing to compare"
    return 0
  fi
  if [ "$(gh_variable INFRA_TFVARS_SHA256)" = "$(tfvars_hash)" ]; then
    info "the CI copy of terraform/infra/terraform.tfvars is up to date"
  else
    warn "the CI copy of terraform/infra/terraform.tfvars is OUTDATED: CI plans with the old values."
    warn "Update it when you are ready: ./scripts/github-ci-secrets.sh"
  fi
}

# ---------- The Gateway's load balancer ----------
# gateway_scheme <gateway>: "internet-facing" or "internal", read from the annotation on the LoadBalancer Service
# that Envoy Gateway made for this Gateway (the platform's EnvoyProxy sets it from gateway.scheme in the tfvars).
# Asked from the cluster, not guessed from the DNS name: the cluster has the setting the NLB was made with.
gateway_scheme() {
  kubectl -n envoy-gateway-system get services -l "gateway.envoyproxy.io/owning-gateway-name=$1" \
    -o jsonpath='{.items[0].metadata.annotations.service\.beta\.kubernetes\.io/aws-load-balancer-scheme}'
}
```

`terraform/app/external-secrets.tf` and `charts/cluster-secret-store/templates/clustersecretstore.yaml`: only "two secrets" became "three secrets" in a comment.

---

## Phase E: the app's manifests (what Argo CD deploys)

### What was done

- **`k8s/apps/feedback-insights/`**: everything of the app that runs in the cluster. Argo CD deploys it (the
  platform's ApplicationSet: one folder of `k8s/apps` = one Application = one namespace, `feedback-insights`).
- **`k8s/jobs/create-admin/`**: the first admin, a one-off Job applied by hand in phase H.
- **The platform:** every project namespace now enforces the `restricted` pod security standard (the ApplicationSet's
  `managedNamespaceMetadata`).
- **The CI** renders and checks the new folders with kubeconform, the CRDs (ExternalSecret, HTTPRoute) against a pinned
  schema catalog.

| File                     | What                                                                                          |
| ------------------------ | --------------------------------------------------------------------------------------------- |
| `kustomization.yaml`     | the list, the common label, the RDS CA ConfigMap, the image (GHCR, the tag written by the CI) |
| `serviceaccounts.yaml`   | `api` (no AWS role), `worker` (Pod Identity: SQS + Bedrock), `jobs` (the database only)       |
| `externalsecrets.yaml`   | three ExternalSecrets by fixed name: Secrets `db`, `config`, `admin`                          |
| `migrate-job.yaml`       | Alembic on every sync, an Argo CD **Sync hook in wave -1**                                    |
| `api-*.yaml`             | Deployment (no `replicas`), Service, HTTPRoute `/api`, HPA 2-6 on CPU, PDB                    |
| `worker-deployment.yaml` | one worker, `AI_PROVIDER=bedrock`, no PDB                                                     |
| `cronjob-*.yaml`         | `digest` (Mondays 06:00 UTC) and `cleanup` (nightly 03:30 UTC)                                |

### How a sync runs

Argo CD applies a sync in **waves** (`argocd.argoproj.io/sync-wave`), lowest first, and waits until a wave is healthy:

| Wave | What                                                                    | Why first                                                      |
| ---- | ----------------------------------------------------------------------- | -------------------------------------------------------------- |
| -2   | ServiceAccounts, the three ExternalSecrets (-> Secrets), the RDS CA     | the migration needs the Secret `db` and the CA                 |
| -1   | the `migrate` Job (a Sync hook, deleted before the next one is created) | the schema must be new before the new code starts              |
| 0    | the api, the worker, the CronJobs, the HTTPRoute, the HPA, the PDB      | after a successful migration only; a failed one stops the sync |

**Not PreSync.** A PreSync hook runs before every resource of the sync. On the very first sync the ExternalSecrets do
not exist yet, so the Secret `db` would not exist and the migration pod would wait for it for ever. In the Sync phase
the waves are kept, and the hook runs after the secrets.

**In the helpdesk project** the deploy build ran the migration and then `kubectl apply`. Here nobody runs commands: the
order is written into the manifests, and Argo CD keeps it on every sync, after every new image.

### Decisions

| Decision                        | Chosen                                                                        | Rejected, and why                                                                                                                                 |
| ------------------------------- | ----------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| The migration                   | a Sync hook in wave -1, on every sync                                         | a PreSync hook (no Secret on the first sync); an init container in the api (every pod would migrate, and the worker would start on an old schema) |
| The first admin                 | a one-off Job in `k8s/jobs/`, applied by hand                                 | a Job in `k8s/apps` (the app refuses an existing user, so it would fail on every sync after the first); the app changed to "create if missing"    |
| The sample data                 | uploaded through the UI in phase H (the 10 MiB test of the whole chain)       | an import Job (the CSV is not in the image, and it would skip CloudFront, the VPC origin and Envoy)                                               |
| The api's replicas              | none in the Deployment; the HPA (2-6, CPU 70%) owns them                      | `replicas: 2` (Argo CD would set it back on every sync, fighting the HPA)                                                                         |
| The worker                      | 1 replica, no PDB                                                             | 2 replicas (double the idle cost; the queue keeps the work while one restarts); a PDB with one replica (it would block every drain)               |
| The RDS CA bundle               | a ConfigMap from the file in git, a fixed name                                | in the image (the app's image stays cloud-neutral); a content-hash name (the one-off Job could not find it)                                       |
| Pod security                    | `restricted` on every project namespace, set by the platform's ApplicationSet | a `Namespace` manifest in the folder (the template's rule: Argo CD creates the namespace, and git may not name a namespace)                       |
| The trusted proxies (client IP) | the app's default (private and loopback ranges)                               | a CIDR list in git (the VPC's range would couple the app to the infra tfvars); checked live in phase H                                            |
| CRDs in the CI                  | kubeconform with the datreeio CRD catalog, pinned to a commit                 | `-ignore-missing-schemas` (an ExternalSecret typo would pass)                                                                                     |

### What the AI part needs here

- **Only the worker** calls Bedrock: its ServiceAccount `worker` is the one Pod Identity knows (`terraform/app`). The
  api runs with `AI_PROVIDER=bedrock` too, but only for the reprocessing estimate (the price of the worker's model):
  its ServiceAccount has no AWS role, so a call from it would be refused.
- **Every value that must match AWS** (the queue URLs, `SQS_MAX_RECEIVES`, the model) comes from the Secret `config`,
  made by Terraform: no number in these manifests can drift from the queue or the role.
- **`MASK_PII`** stays at its default (`true`): e-mails and phone numbers are masked before a text leaves for Bedrock.
- **The worker's readiness** turns red after three provider errors in a row without a retry (the app's `/readyz`):
  `kubectl get pods` shows a model problem without reading the logs.

### Open points

- **Phase F:** the CI writes the image tag into both kustomizations (`k8s/apps/feedback-insights` and
  `k8s/jobs/create-admin`); until then `not-built-yet`, and the pods wait in `ImagePullBackOff`.
- **Phase G:** ServiceMonitors for the api's and the worker's `/metrics`.
- **Phase H:** the first sync before the app root exists (the ExternalSecrets fail, then succeed); the client IP; the
  10 MiB upload (Envoy's and CloudFront's timeouts); Pod Identity with `automountServiceAccountToken: false`;
  botocore's log level (the app's list, item 8).

### How to check it

```bash
kubectl kustomize k8s/apps/feedback-insights | grep -c '^kind:'   # 16 objects
kubectl kustomize k8s/jobs/create-admin | grep -n 'image:'         # the GHCR address with the tag
kubectl kustomize k8s/apps/feedback-insights | grep -n 'sync-wave' # -2, -1: the order of a sync
```

### The code, with its comments

`k8s/apps/feedback-insights/rds-ca/eu-west-1-bundle.pem` is AWS's public certificate bundle, downloaded, not written.

`k8s/apps/feedback-insights/kustomization.yaml`

```yaml
# Feedback Insights on the platform: everything of the app that runs in the cluster. Argo CD deploys this folder
# (the platform's ApplicationSet: k8s/apps/<folder> -> Application and namespace "feedback-insights").
# NOT here, on purpose: the namespace (Argo CD creates it), anything cluster-wide (the External Secrets operator and
# the ClusterSecretStore: terraform/app), and any value with the account id in it (they come from Secrets Manager).
#
# The order of a sync (argocd.argoproj.io/sync-wave, lowest first; Argo CD waits until a wave is healthy):
#   -2  the ServiceAccounts, the ExternalSecrets (-> Secrets db, config, admin), the RDS CA ConfigMap
#   -1  the migrate Job (a Sync hook): the schema first, with the secrets already there
#    0  everything else: the api, the worker, the CronJobs
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

# On every object, for kubectl get -l. Not on the selectors: a Deployment's selector cannot be changed later.
labels:
  - pairs:
      app.kubernetes.io/part-of: feedback-insights
    includeSelectors: false

resources:
  - serviceaccounts.yaml
  - externalsecrets.yaml
  - migrate-job.yaml
  - api-deployment.yaml
  - api-service.yaml
  - api-httproute.yaml
  - api-hpa.yaml
  - api-pdb.yaml
  - worker-deployment.yaml
  - cronjob-digest.yaml
  - cronjob-cleanup.yaml

# The RDS certificate authorities of eu-west-1 (public certificates, no secret): the app verifies the database's
# certificate with them (DB_TLS_CA_PATH). Not in the image: the app's image knows nothing about AWS.
# Source: https://truststore.pki.rds.amazonaws.com/eu-west-1/eu-west-1-bundle.pem
# A fixed name (no content hash): the one-off create-admin Job (k8s/jobs/create-admin) mounts it too, and that folder
# cannot know the hash. A new bundle (rare) then needs a restart: kubectl -n feedback-insights rollout restart deploy.
configMapGenerator:
  - name: rds-ca
    files:
      - rds-ca/eu-west-1-bundle.pem
    options:
      disableNameSuffixHash: true
      annotations:
        argocd.argoproj.io/sync-wave: "-2"

# The one image of the app: the api, the worker, the migration and the CronJobs, each with its own command.
# GHCR, not ECR: an ECR address starts with the account id, and this repository is public (notes: phase D).
# newTag: the commit SHA the image was built from; the CI writes it here (phase F). Until the first build there is
# no image, and the pods wait in ImagePullBackOff.
images:
  - name: api
    newName: ghcr.io/szino/feedback-insights-cloud-native/api
    newTag: not-built-yet
```

`k8s/apps/feedback-insights/serviceaccounts.yaml`

```yaml
# One ServiceAccount per kind of pod: what a pod may do in AWS hangs on its ServiceAccount (Pod Identity).
# None of them may talk to the Kubernetes API: the app never does, so no token is mounted (automount false).
apiVersion: v1
kind: ServiceAccount
metadata:
  name: api # the api: no AWS role at all (it never calls SQS or Bedrock)
  annotations:
    argocd.argoproj.io/sync-wave: "-2"
automountServiceAccountToken: false
---
apiVersion: v1
kind: ServiceAccount
metadata:
  name: worker # Pod Identity: terraform/app/worker-iam.tf associates the role feedback-insights-worker with THIS name
  annotations:
    argocd.argoproj.io/sync-wave: "-2"
automountServiceAccountToken: false
---
apiVersion: v1
kind: ServiceAccount
metadata:
  name: jobs # the migration, the CronJobs and the one-off create-admin Job: the database only, no AWS role
  annotations:
    argocd.argoproj.io/sync-wave: "-2"
automountServiceAccountToken: false
```

`k8s/apps/feedback-insights/externalsecrets.yaml`

```yaml
# The app's three secrets, from AWS Secrets Manager into Kubernetes Secrets of the same short name.
# The store (ClusterSecretStore aws-secrets-manager) and its AWS rights are Terraform's (terraform/app): here only
# WHICH secret, by its fixed name. No ARN, no account id: this file is in a public repository.
# dataFrom.extract: every key of the secret's JSON becomes a key of the Kubernetes Secret, and with envFrom an
# environment variable of the same name (DB_HOST, SQS_QUEUE_URL, ...).
# refreshInterval: a changed value reaches the Kubernetes Secret within an hour. The pods read their environment
# only at start: after a rotation, restart them (kubectl rollout restart).
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: db
  annotations:
    argocd.argoproj.io/sync-wave: "-2" # before the migration (wave -1) needs it
spec:
  refreshInterval: 1h
  secretStoreRef:
    kind: ClusterSecretStore
    name: aws-secrets-manager
  target:
    name: db # DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD
    creationPolicy: Owner # the Secret belongs to this ExternalSecret: deleted with it
  dataFrom:
    - extract:
        key: feedback-insights/db
---
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: config
  annotations:
    argocd.argoproj.io/sync-wave: "-2"
spec:
  refreshInterval: 1h
  secretStoreRef:
    kind: ClusterSecretStore
    name: aws-secrets-manager
  target:
    name: config # AWS_REGION, SQS_QUEUE_URL, SQS_DLQ_URL, SQS_VISIBILITY_SECONDS, SQS_MAX_RECEIVES, BEDROCK_MODEL_ID
    creationPolicy: Owner
  dataFrom:
    - extract:
        key: feedback-insights/config
---
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: admin
  annotations:
    argocd.argoproj.io/sync-wave: "-2"
spec:
  refreshInterval: 1h
  secretStoreRef:
    kind: ClusterSecretStore
    name: aws-secrets-manager
  target:
    name: admin # ADMIN_PASSWORD: read only by the one-off create-admin Job (k8s/jobs/create-admin)
    creationPolicy: Owner
  dataFrom:
    - extract:
        key: feedback-insights/app
```

`k8s/apps/feedback-insights/migrate-job.yaml`

```yaml
# The database schema (Alembic), on EVERY sync, before the new code runs: an Argo CD Sync hook in wave -1.
# Not a PreSync hook: PreSync runs before every resource of the sync, so on the first sync the Secret db (made by
# an ExternalSecret in wave -2) would not exist yet and the Job would wait for ever. In the Sync phase the waves
# are kept: the secrets (-2), this Job (-1), then the api and the worker (0) only after it succeeded.
# In the helpdesk project the deploy build ran the migration before kubectl apply; here Argo CD orders it.
# Safe to run every time: the app takes a MySQL lock (GET_LOCK), and a schema at the newest version is left alone.
apiVersion: batch/v1
kind: Job
metadata:
  name: migrate
  annotations:
    argocd.argoproj.io/hook: Sync
    argocd.argoproj.io/sync-wave: "-1"
    # The previous run's Job is deleted when the next sync creates a new one: its logs stay until then.
    argocd.argoproj.io/hook-delete-policy: BeforeHookCreation
spec:
  backoffLimit: 2 # three tries: a database that is still starting gets a second chance
  activeDeadlineSeconds: 600 # and the whole Job gives up after 10 minutes (a stuck lock, a wrong password)
  template:
    metadata:
      labels:
        app.kubernetes.io/name: migrate
    spec:
      serviceAccountName: jobs
      automountServiceAccountToken: false
      restartPolicy: Never # a failed try is a new pod (its logs stay): backoffLimit counts them
      nodeSelector:
        node-role: apps
      securityContext:
        runAsNonRoot: true # (restricted)
        runAsUser: 10001
        runAsGroup: 10001
        seccompProfile:
          type: RuntimeDefault # (restricted)
      containers:
        - name: migrate
          image: api
          args: ["migrate"]
          envFrom:
            - secretRef:
                name: db
          env:
            - name: DB_TLS
              value: "true"
            - name: DB_TLS_CA_PATH
              value: /etc/rds-ca/eu-west-1-bundle.pem
          resources:
            requests:
              cpu: 100m
              memory: 128Mi
            limits:
              memory: 256Mi
          securityContext:
            allowPrivilegeEscalation: false # (restricted)
            capabilities:
              drop: ["ALL"] # (restricted)
            readOnlyRootFilesystem: true
          volumeMounts:
            - name: tmp
              mountPath: /tmp
            - name: rds-ca
              mountPath: /etc/rds-ca
              readOnly: true
      volumes:
        - name: tmp
          emptyDir:
            sizeLimit: 16Mi
        - name: rds-ca
          configMap:
            name: rds-ca
```

`k8s/apps/feedback-insights/api-deployment.yaml`

```yaml
# The API (FastAPI on :8080). The namespace enforces the "restricted" pod security standard (the platform's
# ApplicationSet labels it): every field it asks for is marked (restricted), without them the pod is refused.
apiVersion: apps/v1
kind: Deployment
metadata:
  name: api
  labels:
    app.kubernetes.io/name: api
spec:
  # No replicas: the HPA (api-hpa.yaml) owns the number. With a value here, Argo CD and the HPA would overwrite
  # each other on every sync (the template's rule, k8s/apps/README.md).
  revisionHistoryLimit: 5
  selector:
    matchLabels:
      app.kubernetes.io/name: api
  strategy:
    type: RollingUpdate
    rollingUpdate:
      # A new pod first, then an old one goes: never fewer ready pods than the HPA asked for.
      maxUnavailable: 0
      maxSurge: 1
  template:
    metadata:
      labels:
        app.kubernetes.io/name: api
    spec:
      serviceAccountName: api # no AWS role
      automountServiceAccountToken: false # the app never talks to the Kubernetes API
      # The Karpenter nodes: the two system nodes are full (the platform's rule).
      nodeSelector:
        node-role: apps
      topologySpreadConstraints:
        # Never two pods on one node: a spot interruption takes one node, so at most one pod (the helpdesk
        # project's live test lost the backend for seconds with both pods on one spot node).
        - maxSkew: 1
          topologyKey: kubernetes.io/hostname
          whenUnsatisfiable: DoNotSchedule
          labelSelector:
            matchLabels:
              app.kubernetes.io/name: api
          matchLabelKeys:
            - pod-template-hash # during a rollout, only the pods of the same version count
        # Over the zones when possible: a preference, not a rule.
        - maxSkew: 1
          topologyKey: topology.kubernetes.io/zone
          whenUnsatisfiable: ScheduleAnyway
          labelSelector:
            matchLabels:
              app.kubernetes.io/name: api
          matchLabelKeys:
            - pod-template-hash
      # The app finishes a request in flight and exits within 25 s of SIGTERM (its smoke test): before the SIGKILL at 30 s.
      terminationGracePeriodSeconds: 30
      securityContext:
        runAsNonRoot: true # (restricted) the image's user is 10001
        runAsUser: 10001
        runAsGroup: 10001
        seccompProfile:
          type: RuntimeDefault # (restricted) the container runtime's default system call filter
      containers:
        - name: api
          image: api # a name only: kustomization.yaml (images) puts the GHCR address and the tag here
          args: ["api"] # the image's entrypoint is feedback-insights; the command picks the part
          ports:
            - name: http
              containerPort: 8080
          # Every key of the two Secrets becomes an environment variable (ExternalSecrets, externalsecrets.yaml).
          # config: the api needs only AWS_REGION and BEDROCK_MODEL_ID of it (the reprocessing estimate is for the
          # worker's model); it ignores the SQS_* keys.
          envFrom:
            - secretRef:
                name: db
            - secretRef:
                name: config
          env:
            - name: DB_TLS # RDS requires TLS (require_secure_transport); the app verifies the certificate and the host
              value: "true"
            - name: DB_TLS_CA_PATH # the RDS CA bundle, mounted below
              value: /etc/rds-ca/eu-west-1-bundle.pem
            - name: AI_PROVIDER # for the reprocessing estimate only: the api never calls the model
              value: bedrock
            - name: COOKIE_SECURE # the session cookie only over HTTPS (the default, written out)
              value: "true"
            - name: LOG_LEVEL
              value: INFO
            # TRUSTED_PROXY_CIDRS: the default (private and loopback ranges) covers the hops in the VPC: CloudFront's
            # VPC origin, the NLB, Envoy. Checked live in phase H: two clients must show two different IPs.
          resources:
            requests: # what the scheduler reserves on a node, and the base of the HPA's percentage
              cpu: 200m
              memory: 256Mi
            limits: # a memory limit (a leak ends in a restart), no CPU limit (it would only throttle)
              memory: 512Mi
          # Ready = can serve: /readyz checks the database. Not ready -> no traffic from Envoy, no restart.
          readinessProbe:
            httpGet:
              path: /readyz
              port: http
            periodSeconds: 10
            failureThreshold: 3
          # Alive = the process answers: /healthz does not touch the database, so a database outage does not
          # restart every pod at once.
          livenessProbe:
            httpGet:
              path: /healthz
              port: http
            periodSeconds: 20
            failureThreshold: 3
          lifecycle:
            # A few seconds for Envoy to remove the pod from its endpoints before the app stops accepting.
            preStop:
              sleep:
                seconds: 5
          securityContext:
            allowPrivilegeEscalation: false # (restricted)
            capabilities:
              drop: ["ALL"] # (restricted) no Linux capabilities at all
            readOnlyRootFilesystem: true # the image is built for it (its smoke test): writable /tmp only
          volumeMounts:
            - name: tmp
              mountPath: /tmp
            - name: rds-ca
              mountPath: /etc/rds-ca
              readOnly: true
      volumes:
        - name: tmp
          emptyDir:
            sizeLimit: 64Mi
        - name: rds-ca
          configMap:
            name: rds-ca
```

`k8s/apps/feedback-insights/api-service.yaml`

```yaml
# The api inside the cluster: Envoy (the Gateway) sends /api here (api-httproute.yaml).
apiVersion: v1
kind: Service
metadata:
  name: api
spec:
  selector:
    app.kubernetes.io/name: api
  ports:
    - name: http
      port: 80
      targetPort: http # the container's port 8080, by name
```

`k8s/apps/feedback-insights/api-httproute.yaml`

```yaml
# /api on the platform's Gateway -> the api. CloudFront sends /api/* here through its VPC origin (terraform/app/api.tf);
# everything else is the frontend from S3. The Gateway accepts the route because Argo CD labels the namespace
# gateway-access=true (the platform's ApplicationSet).
# /healthz, /readyz and /metrics are not under /api: they stay inside the cluster.
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: api
spec:
  parentRefs:
    - name: public # the Gateway (platform tfvars: gateway.name)
      namespace: gateway
      sectionName: http # its listener (port 80)
  # No hostnames: the Host is CloudFront's domain, which changes with every build. The Gateway is internal: only
  # CloudFront's VPC origin reaches it.
  rules:
    - matches:
        - path:
            type: PathPrefix
            value: /api # /api, /api/...; not /apifoo
      backendRefs:
        - name: api
          port: 80
```

`k8s/apps/feedback-insights/api-hpa.yaml`

```yaml
# The api's number of pods: from 2 (one may go away while the other answers) to 6, on CPU.
# More pods than the nodes hold -> pending pods -> Karpenter starts a node (the load test of phase H).
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: api
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: api
  minReplicas: 2
  maxReplicas: 6 # a ceiling for a lab: 6 x 200m CPU fits in two medium nodes
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 70 # of the request (200m): above 140m on average, one more pod
  behavior:
    scaleDown:
      stabilizationWindowSeconds: 300 # 5 minutes of low load before a pod goes: no flapping after a burst
```

`k8s/apps/feedback-insights/api-pdb.yaml`

```yaml
# A voluntary eviction (a Karpenter consolidation, a node drain) may take only one api pod at a time.
# Not a forced one: a spot interruption with its 2-minute warning ends with a forced termination (the spread rule in
# api-deployment.yaml keeps the pods on different nodes for that).
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: api
spec:
  minAvailable: 1
  selector:
    matchLabels:
      app.kubernetes.io/name: api
```

`k8s/apps/feedback-insights/worker-deployment.yaml`

```yaml
# The worker: the outbox dispatcher (new items -> SQS), the tagging loop (SQS -> Bedrock -> the database) and the
# dead-letter drain. Its health server listens on :8080 (/healthz, /readyz, /metrics), not reachable from outside.
# Its AWS rights come from its ServiceAccount through Pod Identity (terraform/app/worker-iam.tf): no access key.
apiVersion: apps/v1
kind: Deployment
metadata:
  name: worker
  labels:
    app.kubernetes.io/name: worker
spec:
  # One worker: enough for the sample (4000 items), and every Bedrock call costs money. More workers are safe (the
  # app fences a message by its attempt count), so this could become an HPA on the queue's length later.
  replicas: 1
  revisionHistoryLimit: 5
  selector:
    matchLabels:
      app.kubernetes.io/name: worker
  # No PodDisruptionBudget: with one replica, minAvailable 1 would block every node drain and consolidation.
  # A worker that goes away loses nothing: its messages come back after the visibility timeout.
  template:
    metadata:
      labels:
        app.kubernetes.io/name: worker
    spec:
      serviceAccountName: worker # Pod Identity: SQS + bedrock:InvokeModel
      automountServiceAccountToken: false # the Pod Identity agent mounts its own token; the Kubernetes API is not needed
      nodeSelector:
        node-role: apps
      # The worker stops within 25 s of SIGTERM (its smoke test): it finishes the batch in hand.
      terminationGracePeriodSeconds: 30
      securityContext:
        runAsNonRoot: true # (restricted)
        runAsUser: 10001
        runAsGroup: 10001
        seccompProfile:
          type: RuntimeDefault # (restricted)
      containers:
        - name: worker
          image: api # the same image as the api (kustomization.yaml)
          args: ["worker"]
          ports:
            - name: health
              containerPort: 8080
          # config: AWS_REGION, the queues' URLs, SQS_VISIBILITY_SECONDS, SQS_MAX_RECEIVES, BEDROCK_MODEL_ID. All from
          # terraform/app (secrets.tf), the same values the queue and the role were made with: the worker checks
          # SQS_MAX_RECEIVES against the queue's redrive policy at start and refuses to run if they differ.
          envFrom:
            - secretRef:
                name: db
            - secretRef:
                name: config
          env:
            - name: DB_TLS
              value: "true"
            - name: DB_TLS_CA_PATH
              value: /etc/rds-ca/eu-west-1-bundle.pem
            - name: AI_PROVIDER # the real model (paid): the fake provider is for local runs only
              value: bedrock
            - name: LOG_LEVEL
              value: INFO
            # MASK_PII: the default (true) masks e-mails and phone numbers before a text goes to Bedrock.
          resources:
            requests:
              cpu: 100m # mostly waiting for SQS and Bedrock
              memory: 256Mi
            limits:
              memory: 512Mi
          # Ready: the database answers and the provider has not failed 3 times in a row without a retry (the
          # worker's /readyz turns 503 then). No Service: readiness only shows the state (kubectl get pods).
          readinessProbe:
            httpGet:
              path: /readyz
              port: health
            periodSeconds: 15
            failureThreshold: 3
          # Alive: the process and its loop answer; /healthz keeps answering while the database hangs.
          livenessProbe:
            httpGet:
              path: /healthz
              port: health
            periodSeconds: 30
            failureThreshold: 3
          securityContext:
            allowPrivilegeEscalation: false # (restricted)
            capabilities:
              drop: ["ALL"] # (restricted)
            readOnlyRootFilesystem: true
          volumeMounts:
            - name: tmp
              mountPath: /tmp
            - name: rds-ca
              mountPath: /etc/rds-ca
              readOnly: true
      volumes:
        - name: tmp
          emptyDir:
            sizeLimit: 64Mi
        - name: rds-ca
          configMap:
            name: rds-ca
```

`k8s/apps/feedback-insights/cronjob-digest.yaml`

```yaml
# The weekly digest: every Monday at 06:00 UTC, for the last full week (the app's digest command).
# The digests page shows it; nothing is sent anywhere. The AI is not called: the digest counts the stored tags.
apiVersion: batch/v1
kind: CronJob
metadata:
  name: digest
spec:
  schedule: "0 6 * * 1"
  timeZone: Etc/UTC # written out: the schedule does not depend on the cluster's time zone
  concurrencyPolicy: Forbid # a run that is still going blocks the next one, they never overlap
  startingDeadlineSeconds: 3600 # a run missed by up to an hour (e.g. no node) still starts; older ones are skipped
  successfulJobsHistoryLimit: 1 # the last good run stays for its logs
  failedJobsHistoryLimit: 3 # and the last three bad ones
  jobTemplate:
    spec:
      backoffLimit: 1 # one retry, then the run counts as failed
      activeDeadlineSeconds: 900 # 15 minutes at most
      template:
        metadata:
          labels:
            app.kubernetes.io/name: digest
        spec:
          serviceAccountName: jobs
          automountServiceAccountToken: false
          restartPolicy: Never
          nodeSelector:
            node-role: apps
          securityContext:
            runAsNonRoot: true # (restricted)
            runAsUser: 10001
            runAsGroup: 10001
            seccompProfile:
              type: RuntimeDefault # (restricted)
          containers:
            - name: digest
              image: api
              args: ["digest"]
              envFrom:
                - secretRef:
                    name: db
              env:
                - name: DB_TLS
                  value: "true"
                - name: DB_TLS_CA_PATH
                  value: /etc/rds-ca/eu-west-1-bundle.pem
              resources:
                requests:
                  cpu: 100m
                  memory: 128Mi
                limits:
                  memory: 256Mi
              securityContext:
                allowPrivilegeEscalation: false # (restricted)
                capabilities:
                  drop: ["ALL"] # (restricted)
                readOnlyRootFilesystem: true
              volumeMounts:
                - name: tmp
                  mountPath: /tmp
                - name: rds-ca
                  mountPath: /etc/rds-ca
                  readOnly: true
          volumes:
            - name: tmp
              emptyDir:
                sizeLimit: 16Mi
            - name: rds-ca
              configMap:
                name: rds-ca
```

`k8s/apps/feedback-insights/cronjob-cleanup.yaml`

```yaml
# Every night at 03:30 UTC: expired sessions and old login failures are deleted (the app's cleanup command).
# Logins remove a user's own expired sessions; this removes the rest (users who never come back).
apiVersion: batch/v1
kind: CronJob
metadata:
  name: cleanup
spec:
  schedule: "30 3 * * *"
  timeZone: Etc/UTC # written out: the schedule does not depend on the cluster's time zone
  concurrencyPolicy: Forbid # a run that is still going blocks the next one, they never overlap
  startingDeadlineSeconds: 3600 # a run missed by up to an hour (e.g. no node) still starts; older ones are skipped
  successfulJobsHistoryLimit: 1 # the last good run stays for its logs
  failedJobsHistoryLimit: 3 # and the last three bad ones
  jobTemplate:
    spec:
      backoffLimit: 1 # one retry, then the run counts as failed
      activeDeadlineSeconds: 900 # 15 minutes at most
      template:
        metadata:
          labels:
            app.kubernetes.io/name: cleanup
        spec:
          serviceAccountName: jobs
          automountServiceAccountToken: false
          restartPolicy: Never
          nodeSelector:
            node-role: apps
          securityContext:
            runAsNonRoot: true # (restricted)
            runAsUser: 10001
            runAsGroup: 10001
            seccompProfile:
              type: RuntimeDefault # (restricted)
          containers:
            - name: cleanup
              image: api
              args: ["cleanup"]
              envFrom:
                - secretRef:
                    name: db
              env:
                - name: DB_TLS
                  value: "true"
                - name: DB_TLS_CA_PATH
                  value: /etc/rds-ca/eu-west-1-bundle.pem
              resources:
                requests:
                  cpu: 100m
                  memory: 128Mi
                limits:
                  memory: 256Mi
              securityContext:
                allowPrivilegeEscalation: false # (restricted)
                capabilities:
                  drop: ["ALL"] # (restricted)
                readOnlyRootFilesystem: true
              volumeMounts:
                - name: tmp
                  mountPath: /tmp
                - name: rds-ca
                  mountPath: /etc/rds-ca
                  readOnly: true
          volumes:
            - name: tmp
              emptyDir:
                sizeLimit: 16Mi
            - name: rds-ca
              configMap:
                name: rds-ca
```

`k8s/jobs/create-admin/kustomization.yaml`

```yaml
# The first admin: a one-off Job, applied by hand once the app runs (phase H), NOT by Argo CD.
#   kubectl apply -k k8s/jobs/create-admin
#   kubectl -n feedback-insights wait --for=condition=complete job/create-admin --timeout=5m
# Not in k8s/apps on purpose: it is an operator's action, not a desired state. The app refuses to create a user that
# exists (it never resets a working admin's password), so a Job that Argo CD re-ran would fail on every sync.
# The password: the Secret admin (k8s/apps/feedback-insights/externalsecrets.yaml, from feedback-insights/app):
#   aws secretsmanager get-secret-value --secret-id feedback-insights/app --query SecretString --output text | jq -r .ADMIN_PASSWORD
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

namespace: feedback-insights # the app's namespace (Argo CD made it)

resources:
  - job.yaml

# The same image and tag as the app (k8s/apps/feedback-insights/kustomization.yaml): the CI updates both (phase F).
images:
  - name: api
    newName: ghcr.io/szino/feedback-insights-cloud-native/api
    newTag: not-built-yet
```

`k8s/jobs/create-admin/job.yaml`

```yaml
# Creates the user "admin" with the password from Secrets Manager. Deletes itself 10 minutes after it finished.
apiVersion: batch/v1
kind: Job
metadata:
  name: create-admin
  labels:
    app.kubernetes.io/part-of: feedback-insights
spec:
  backoffLimit: 0 # no retry: "exists already" or a bad password would only fail again
  ttlSecondsAfterFinished: 600 # gone after 10 minutes: its logs can be read until then
  template:
    metadata:
      labels:
        app.kubernetes.io/name: create-admin
    spec:
      serviceAccountName: jobs
      automountServiceAccountToken: false
      restartPolicy: Never
      nodeSelector:
        node-role: apps
      securityContext:
        runAsNonRoot: true # (restricted)
        runAsUser: 10001
        runAsGroup: 10001
        seccompProfile:
          type: RuntimeDefault # (restricted)
      containers:
        - name: create-admin
          image: api
          # The app reads the password from stdin (--password-stdin), never from an argument: an argument would be
          # visible to anyone who can list the processes. The shell only pipes the variable into it.
          command: ["/bin/sh", "-c"]
          args:
            - printf '%s\n' "$ADMIN_PASSWORD" | exec feedback-insights create-admin --username admin --password-stdin
          envFrom:
            - secretRef:
                name: db
          env:
            - name: ADMIN_PASSWORD
              valueFrom:
                secretKeyRef:
                  name: admin
                  key: ADMIN_PASSWORD
            - name: DB_TLS
              value: "true"
            - name: DB_TLS_CA_PATH
              value: /etc/rds-ca/eu-west-1-bundle.pem
          resources:
            requests:
              cpu: 100m
              memory: 128Mi
            limits:
              memory: 256Mi # argon2id hashing needs a little memory
          securityContext:
            allowPrivilegeEscalation: false # (restricted)
            capabilities:
              drop: ["ALL"] # (restricted)
            readOnlyRootFilesystem: true
          volumeMounts:
            - name: tmp
              mountPath: /tmp
            - name: rds-ca
              mountPath: /etc/rds-ca
              readOnly: true
      volumes:
        - name: tmp
          emptyDir:
            sizeLimit: 16Mi
        - name: rds-ca
          configMap:
            name: rds-ca # made by Argo CD with the app (k8s/apps/feedback-insights/kustomization.yaml)
```

`terraform/platform/modules/gitops/charts/gitops-apps/templates/applicationset.yaml`

````yaml
# One Argo CD Application per folder of <path> (e.g. k8s/apps/backend -> Application "backend" in namespace backend).
# The {{` ... `}} parts are NOT Helm: Helm prints them as they are, the ApplicationSet controller fills them in.
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata:
  name: project-apps
  namespace: {{ .Release.Namespace }}
spec:
  goTemplate: true
  goTemplateOptions: ["missingkey=error"]

  generators:
    - git:
        repoURL: {{ required "repoURL is required" .Values.repoURL | quote }}
        revision: {{ required "revision is required" .Values.revision | quote }}
        directories:
          - path: {{ printf "%s/*" (required "path is required" .Values.path) | quote }}

  template:
    metadata:
      name: '{{`{{ .path.basename }}`}}'
      # Deleting the Application deletes what it deployed (teardown, or a folder removed from git).
      # The name changed in Argo CD 3: the old resources-finalizer.argoproj.io is now IGNORED (no error, no
      # cleanup: the Application stays "Deleting" forever, live test 2). Check after an upgrade:
      #   kubectl -n argocd exec argo-cd-argocd-application-controller-0 -- sh -c \
      #     "grep -aoE 'resources-finalizer[a-z0-9./-]*' \$(command -v argocd-application-controller) | sort -u"
      finalizers:
        - resources-finalizer.argocd.argoproj.io
    spec:
      project: project # fixed here, not in git
      source:
        repoURL: {{ .Values.repoURL | quote }}
        targetRevision: {{ .Values.revision | quote }}
        path: '{{`{{ .path.path }}`}}'
      destination:
        server: https://kubernetes.default.svc
        namespace: '{{`{{ .path.basename }}`}}'
      syncPolicy:
        automated:
          prune: true    # removed from git -> removed from the cluster
          selfHeal: true # changed by hand -> changed back
        syncOptions:
          - CreateNamespace=true
        # The namespace Argo CD creates may attach routes to the public Gateway: the permission only;
        # the app is public only if its folder has an HTTPRoute
        managedNamespaceMetadata:
          labels:
            gateway-access: "true"
            # Every project namespace enforces the "restricted" pod security standard: no root, no privilege
            # escalation, no capabilities, a seccomp profile. A pod that asks for more is refused at creation
            # (the platform's own namespaces are Terraform's, with their own levels).
            pod-security.kubernetes.io/enforce: restricted
            pod-security.kubernetes.io/warn: restricted```

`.github/workflows/terraform-pr.yml` (the new step and its pinned catalog)

```yaml
      # The JSON schemas of CRDs (ExternalSecret, HTTPRoute) for kubeconform: the datreeio/CRDs-catalog, pinned to a
      # commit (a moving branch could change what the check accepts). Update: gh api repos/datreeio/CRDs-catalog/commits/main --jq .sha
      CRDS_CATALOG_REF: CRDS_CATALOG_SHA_HERE

      # The project's own manifests: what Argo CD deploys (k8s/apps) and the one-off Jobs (k8s/jobs). Their CRDs
      # (ExternalSecret, HTTPRoute) are checked against the pinned catalog; a kind with no schema anywhere fails.
      - name: k8s apps and jobs (kustomize + kubeconform)
        run: |
          shopt -s nullglob
          for dir in k8s/apps/*/ k8s/jobs/*/; do
            echo "::group::$dir"
            kubectl kustomize "$dir" | "$RUNNER_TEMP/kubeconform" -strict -summary -output pretty \
              -kubernetes-version "$KUBERNETES_VERSION" -schema-location default \
              -schema-location "https://raw.githubusercontent.com/datreeio/CRDs-catalog/${CRDS_CATALOG_REF}/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json"
            echo "::endgroup::"
          done
````

`k8s/apps/README.md`: the image rule now says GHCR for this project.

### A fix after the merge: the CA bundle was not in git, and the CI did not notice

After the merge, the commit's file list had no `rds-ca/eu-west-1-bundle.pem`. Two mistakes, one hiding the other:

- **`.gitignore` ignores every `*.pem`** (the template's rule for private keys), so `git add -A` skipped the
  bundle. Locally `kubectl kustomize` worked, because the file was on the disk. Fix: an exception for
  `k8s/apps/*/rds-ca/*.pem` only. The bundle holds AWS's public certificates, no private key; every other `.pem`
  stays ignored (`git check-ignore -v` shows which rule decides).
- **The CI went green without the file.** In `kubectl kustomize "$dir" | kubeconform ...` the kustomize failed, but a
  step without `shell: bash` runs as `bash -e {0}`, without `pipefail`: only the last command of a pipe counts, and
  kubeconform with an empty input finds nothing wrong. Fix: `defaults.run.shell: bash` on the `helm-charts` job, which
  GitHub runs as `bash --noprofile --norc -eo pipefail {0}`.

The template has the same pipe without `pipefail` (the `k8s/examples` step): to the template's list. It is the CI's
version of the `| tail` lesson of the app's Claude Code experiment: a pipe hides the exit code of its first command.

`.gitignore` (the changed lines)

```text
*.pem
# Except the RDS certificate authorities: AWS's PUBLIC certificates (no private key), which the app's pods need to
# verify the database (k8s/apps/<app>/rds-ca/, a ConfigMap). Argo CD reads them from git, so they must be in it.
!k8s/apps/*/rds-ca/*.pem
*.key
```

`.github/workflows/terraform-pr.yml` (the `helm-charts` job)

```yaml
    # `shell: bash` runs every step with -o pipefail: in `kubectl kustomize ... | kubeconform` a failing kustomize
    # then fails the step. The default shell (bash -e, no pipefail) let it pass with an empty input: a missing file
    # in k8s/apps went green (phase E, the RDS CA bundle that .gitignore had kept out of git).
    defaults:
      run:
        shell: bash
```

---

## Phase F: the deploy

### What was done

- **A GitHub App, `szino-fi-deploy-bot`** (Szino made it in the browser): the identity that writes a new image tag
  into git. Two rights only (Contents and Pull requests: write), installed on this repository only, no webhook. Its
  ids are repository variables (`DEPLOY_BOT_APP_ID`, `DEPLOY_BOT_CLIENT_ID`, not secret), its private key the secret
  `DEPLOY_BOT_PRIVATE_KEY`; the downloaded key file was deleted at once.
- **`deploy-api.yml`**: on a merge that changes `apps/api`, the image to GHCR, then the bot's pull request with the
  new tag, merged by auto-merge when the checks are green. Argo CD does the rest.
- **`deploy-frontend.yml`**: on a merge that changes `apps/frontend`, in the `production` environment: build, S3,
  CloudFront.
- **`github-setup.sh`**: squash merges only, auto-merge allowed, branches deleted after the merge.
- **Dependabot**: the app's Python (uv) and npm packages, its base images, and the `app` Terraform root.

### How a backend change reaches the cluster

```text
a pull request changing apps/api, merged
  └─ deploy-api / image   build, push ghcr.io/szino/feedback-insights-cloud-native/api:<sha>   (GITHUB_TOKEN)
  └─ deploy-api / bump    the bot: branch deploy/api-<sha>, newTag = <sha> in both kustomizations,
                          a pull request, auto-merge                                         (the App's token)
       └─ the 7 required checks run on it -> green -> the ruleset merges it
            └─ Argo CD sees the commit: wave -2 (secrets), -1 (the migration), 0 (api, worker roll over)
```

Nobody and nothing outside the cluster holds a right on the cluster. The CI's whole part is two things: an image in a
registry, and a commit in git. Rolling back is the same path backwards: `git revert` of the bot's commit (a pull
request), and Argo CD deploys the previous tag.

### Decisions

| Decision                    | Chosen                                                                                                   | Rejected, and why                                                                                                                                                                                                 |
| --------------------------- | -------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Who writes the tag into git | **a GitHub App** (the bot), a pull request with auto-merge                                               | `GITHUB_TOKEN` (its pull request starts no workflow: the required checks never run); Szino's personal token (long-lived, his name on every deploy, stops silently when it expires); by hand (no automatic deploy) |
| Through a pull request      | yes, the same ruleset as for people                                                                      | a ruleset bypass for the bot (a token that can push to main unchecked is the most valuable thing to steal)                                                                                                        |
| The token                   | `create-github-app-token`, narrowed to this repository and the two rights                                | the App's private key used directly (a key is forever, a token is one hour and revoked at the end of the job)                                                                                                     |
| The registry login          | the workflow's `GITHUB_TOKEN` with `packages: write`                                                     | an AWS role (ECR): none needed on GHCR                                                                                                                                                                            |
| Docker in the workflow      | the runner's `docker` command                                                                            | the `docker/*` actions (three more third-party actions to pin and trust for four commands)                                                                                                                        |
| Two deploys close together  | `concurrency` cancels the older run; the bump closes older open deploy pull requests                     | both pull requests open (the second conflicts on the same line once the first is merged)                                                                                                                          |
| The frontend's caching      | `assets/` a year (`immutable`, hashed names), the rest `no-cache`, then an invalidation of `/index.html` | one rule for all (either stale pages or every asset fetched again)                                                                                                                                                |
| The frontend's approval     | the `production` environment: Szino approves                                                             | none (the role can change what every visitor loads)                                                                                                                                                               |

**The first deploy happens at the merge of this phase.** `deploy-api.yml` runs on a change of itself too, so the merge
of this pull request builds the first image and opens the first deploy pull request, before any AWS exists. Argo CD is
not running yet, which is fine: git is ready for phase H.

**The package's visibility.** A new GHCR package may start private. The cluster pulls without credentials, so it must
be public: checked after the first build (`gh api user/packages/container/feedback-insights-cloud-native%2Fapi --jq
.visibility`), and if needed changed once in the browser (the package's settings, "Change visibility").

### What the AI part needs here

Nothing new, on purpose: a new model or prompt is a code change in `apps/api`, and it goes the same way as any other.
The model's id is not in the manifests (it comes from Terraform through the Secret `config`), so a deploy cannot
point the worker at a model its role does not allow.

### How to check it

```bash
gh api "repos/SziNo/feedback-insights-cloud-native" --jq '{allow_auto_merge, delete_branch_on_merge}'
gh run list --workflow deploy-api.yml --limit 3
gh pr list --search "head:deploy/api-"                # the bot's pull request, auto-merge on
git log -3 --format='%h %an %s' -- k8s/apps/feedback-insights/kustomization.yaml
```

### The code, with its comments

`.github/workflows/deploy-api.yml`

```yaml
# The backend's deploy, the GitOps way: this workflow never touches the cluster.
#
#   a merge into main that changes apps/api
#     -> image: build it, push it to GHCR as ghcr.io/<owner>/<repo>/api:<commit SHA>
#     -> bump:  the deploy bot (a GitHub App) opens a pull request that writes the SHA into the two kustomizations
#               (k8s/apps/feedback-insights, k8s/jobs/create-admin) and turns on auto-merge
#     -> the 7 required checks run on it, the ruleset merges it, Argo CD sees the new tag in git and syncs:
#        the migration (a Sync hook), then the api and the worker roll over to the new image.
#
# Why a GitHub App and not the workflow's own GITHUB_TOKEN: main takes only pull requests with green checks, and a
# pull request opened with GITHUB_TOKEN starts no workflow (GitHub's guard against loops), so the checks would never
# run and it would wait for ever. The App's token is a different identity: its pull request runs the checks.
# The bot's pull request changes only k8s/, so it starts no new image build: no loop.
name: deploy-api

on:
  push:
    branches: [main]
    paths:
      - apps/api/**
      - .github/workflows/deploy-api.yml # a change of this workflow is tried at once
  workflow_dispatch: # by hand: the first deploy of a fresh lab (gh workflow run deploy-api.yml)

# No permissions by default; each job asks only for what it needs.
permissions: {}

# One deploy at a time, the newest wins: an older run still in progress is cancelled. Its image may be pushed, but
# only the newest SHA gets a pull request (and the bump job closes older open ones).
concurrency:
  group: deploy-api
  cancel-in-progress: true

jobs:
  image:
    name: image
    runs-on: ubuntu-24.04
    timeout-minutes: 20
    permissions:
      contents: read
      packages: write # push to GHCR with GITHUB_TOKEN: no AWS role, no other secret
    outputs:
      image: ${{ steps.push.outputs.image }}
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false

      # Tag = the commit SHA: a fixed tag, never latest, so git always says which image runs.
      # If the tag already exists (a re-run of the same commit), nothing is built.
      - name: Build and push
        id: push
        env:
          GH_TOKEN: ${{ github.token }}
          ACTOR: ${{ github.actor }}
          REPOSITORY: ${{ github.repository }}
          SHA: ${{ github.sha }}
        run: |
          # GHCR names must be lowercase (SziNo -> szino)
          image="ghcr.io/${REPOSITORY,,}/api:$SHA"
          echo "image=$image" >> "$GITHUB_OUTPUT"

          printf '%s' "$GH_TOKEN" | docker login ghcr.io --username "$ACTOR" --password-stdin

          if docker manifest inspect "$image" > /dev/null 2>&1; then
            echo "Image $image already exists: nothing to build"
            exit 0
          fi

          # The source label links the package to this repository (its page shows the repository, and the
          # repository's Actions may push to it). --pull: always the newest base image.
          docker build --pull \
            --label "org.opencontainers.image.source=https://github.com/$REPOSITORY" \
            --label "org.opencontainers.image.revision=$SHA" \
            --tag "$image" apps/api
          docker push "$image"
          echo "### Pushed \`$image\`" >> "$GITHUB_STEP_SUMMARY"

  bump:
    name: bump
    needs: image
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    permissions: {} # everything below is done with the deploy bot's own token, not GITHUB_TOKEN
    steps:
      # A token of the deploy bot: valid for an hour, for THIS repository only, and narrowed to the two rights the
      # bump needs (the App itself has no more either). It is revoked at the end of the job.
      - name: Deploy bot token
        id: bot
        uses: actions/create-github-app-token@acaece7d8da19e4b5d04e168913c70a76932682e # v3.5.0
        with:
          client-id: ${{ vars.DEPLOY_BOT_CLIENT_ID }}
          private-key: ${{ secrets.DEPLOY_BOT_PRIVATE_KEY }}
          repositories: ${{ github.event.repository.name }}
          permission-contents: write # a branch and a commit
          permission-pull-requests: write # the pull request and its auto-merge

      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          ref: main # the newest main, not the commit that started the run: the bump goes on top of it
          token: ${{ steps.bot.outputs.token }}
          persist-credentials: false # the token is given to git push below, not left in .git/config

      - name: Write the new tag
        env:
          SHA: ${{ github.sha }}
        run: |
          # yq (on the runner) edits the YAML in place and keeps the comments
          for file in k8s/apps/feedback-insights/kustomization.yaml k8s/jobs/create-admin/kustomization.yaml; do
            yq -i '(.images[] | select(.name == "api")).newTag = strenv(SHA)' "$file"
            grep -n "newTag:" "$file"
          done
          if git diff --quiet; then
            echo "The tag is already $SHA: nothing to deploy"
            echo "unchanged=true" >> "$GITHUB_ENV"
          fi

      - name: Open the pull request, auto-merge
        if: env.unchanged != 'true'
        env:
          GH_TOKEN: ${{ steps.bot.outputs.token }}
          BOT_SLUG: ${{ steps.bot.outputs.app-slug }}
          IMAGE: ${{ needs.image.outputs.image }}
          REPOSITORY: ${{ github.repository }}
          SHA: ${{ github.sha }}
        run: |
          short=${SHA:0:7}
          branch="deploy/api-$short"

          # Older deploy pull requests still open (a previous run not merged yet): closed, this one replaces them.
          # Otherwise they would conflict on the same line once this one is merged.
          gh pr list --repo "$REPOSITORY" --state open --json number,headRefName \
            --jq '.[] | select(.headRefName | startswith("deploy/api-")) | .number' \
            | while read -r number; do
                gh pr close "$number" --repo "$REPOSITORY" --delete-branch --comment "Replaced by the deploy of $short."
              done

          # The commit's author: the bot's own account (<id>+<slug>[bot]), so git log shows who changed the tag
          bot_id=$(gh api "users/${BOT_SLUG}%5Bbot%5D" --jq .id)
          git config user.name "${BOT_SLUG}[bot]"
          git config user.email "${bot_id}+${BOT_SLUG}[bot]@users.noreply.github.com"

          git switch -c "$branch"
          git commit -am "deploy: api $short"
          # The token only for this push, through a header (as actions/checkout does), never in .git/config
          auth=$(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)
          echo "::add-mask::$auth"
          git -c "http.https://github.com/.extraheader=AUTHORIZATION: basic $auth" push origin "$branch"

          url=$(gh pr create --repo "$REPOSITORY" --base main --head "$branch" \
            --title "deploy: api $short" \
            --body "Image \`$IMAGE\` (built from $SHA). Merged by auto-merge once the required checks are green; Argo CD then deploys it.")
          gh pr merge "$url" --auto --squash --delete-branch
          echo "### Deploy pull request: $url" >> "$GITHUB_STEP_SUMMARY"
```

`.github/workflows/deploy-frontend.yml`

```yaml
# The frontend's deploy: build the React app, upload it to the S3 bucket, tell CloudFront to fetch the new index.html.
# Not GitOps: static files in a bucket are not a Kubernetes object, so Argo CD has nothing to do with them.
# In the `production` environment: Szino approves every run, only main may run it, and only its jobs read the
# frontend role, the bucket and the distribution (set by scripts/github-ci-secrets.sh after terraform/app's apply).
name: deploy-frontend

on:
  push:
    branches: [main]
    paths:
      - apps/frontend/**
      - .github/workflows/deploy-frontend.yml
  workflow_dispatch: # by hand: the first deploy of a fresh lab (gh workflow run deploy-frontend.yml)

permissions: {}

concurrency:
  group: deploy-frontend
  cancel-in-progress: false # an upload is never cut in half: the next one waits

jobs:
  frontend:
    name: frontend
    # Off until the lab is built and its values are in GitHub (scripts/github-ci-secrets.sh sets CI_AWS_ENABLED)
    if: vars.CI_AWS_ENABLED == 'true'
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    environment: production # the approval; and the OIDC sub ends with :environment:production (the role's trust)
    permissions:
      contents: read
      id-token: write # the OIDC token for AWS
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false

      - uses: actions/setup-node@8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce # v7.2.0
        with:
          node-version: "24"

      # The same commands as app-ci's frontend job: the checks passed there, this only builds.
      - name: Build
        working-directory: apps/frontend
        run: |
          npm ci
          npm run build

      - uses: aws-actions/configure-aws-credentials@dc15517bef6b1d2dbba9c6871a971c61ecfbc08e # v6.3.2
        with:
          role-to-assume: ${{ secrets.AWS_ROLE_FRONTEND_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
          role-session-name: gha-frontend-${{ github.run_id }} # shows up in CloudTrail
          mask-aws-account-id: true

      # Two uploads, two cache rules:
      #   assets/  the hashed files (index-3f9a1c.js): a new build has new names, so a browser may keep them a year
      #   the rest index.html and the like: always asked again, so a new build is seen at once
      # --delete: files of an older build go; the assets last, so the new index.html never points at a deleted file.
      - name: Upload to S3
        env:
          BUCKET: ${{ secrets.FRONTEND_BUCKET }}
        run: |
          aws s3 sync apps/frontend/dist/assets "s3://$BUCKET/assets" \
            --cache-control "public, max-age=31536000, immutable"
          aws s3 sync apps/frontend/dist "s3://$BUCKET" --exclude "assets/*" --delete \
            --cache-control "no-cache"
          aws s3 sync apps/frontend/dist/assets "s3://$BUCKET/assets" --delete \
            --cache-control "public, max-age=31536000, immutable"

      # The edge locations may hold the old index.html for a while: drop it, and wait until they did.
      - name: Refresh CloudFront
        env:
          DISTRIBUTION: ${{ vars.CLOUDFRONT_DISTRIBUTION_ID }}
        run: |
          id=$(aws cloudfront create-invalidation --distribution-id "$DISTRIBUTION" --paths "/index.html" "/" \
            --query Invalidation.Id --output text)
          aws cloudfront wait invalidation-completed --distribution-id "$DISTRIBUTION" --id "$id"
          echo "### Frontend deployed (invalidation $id)" >> "$GITHUB_STEP_SUMMARY"
```

`.github/dependabot.yml`

```yaml
# Dependabot: opens pull requests when a dependency has a newer version.
# Docs: https://docs.github.com/en/code-security/dependabot/working-with-dependabot/dependabot-options-reference
#
# NOT covered here: Helm chart versions (LB controller, Karpenter, Envoy Gateway). They are in the
# git-ignored terraform.tfvars, so check them by hand: helm search repo / helm show chart.
version: 2

updates:
  # GitHub Actions: the workflows pin every action to a full commit SHA with the version in a comment,
  # e.g. actions/checkout@<sha> # v5.0.0. Dependabot updates the SHA and the comment together.
  - package-ecosystem: github-actions
    directory: / # means .github/workflows/
    schedule:
      interval: weekly
      day: monday
      time: "06:00"
      timezone: Europe/Budapest
    cooldown:
      default-days: 7 # wait a week after a release (a hijacked release is usually pulled by then)
    groups:
      github-actions: # all action updates in ONE pull request
        patterns: ["*"]
    commit-message:
      prefix: ci

  # Terraform providers: updates the .terraform.lock.hcl of each ROOT.
  # Modules are not listed: they only set a minimum (>= 6.0), the roots pin the version.
  - package-ecosystem: terraform
    directories:
      - /terraform/bootstrap
      - /terraform/infra
      - /terraform/platform
      - /terraform/account
      - /terraform/app # the project's own root (RDS, SQS, CloudFront, External Secrets)
    schedule:
      interval: weekly
      day: monday
      time: "06:00"
      timezone: Europe/Budapest
    cooldown:
      default-days: 7
    groups:
      terraform-providers: # aws, helm, kubernetes in ONE pull request
        patterns: ["*"]
    commit-message:
      prefix: terraform

  # The app's base image (apps/api/Dockerfile: the Python and uv images, pinned by digest).
  # A merged update changes apps/api: deploy-api.yml builds and deploys it like any other change.
  - package-ecosystem: docker
    directories:
      - /apps/api
    schedule:
      interval: weekly
      day: monday
      time: "06:00"
      timezone: Europe/Budapest
    cooldown:
      default-days: 7
    commit-message:
      prefix: api

  # The backend's Python packages (apps/api/uv.lock). Minor and patch updates in one pull request; a major one
  # gets its own (it may break the code, and app-backend's tests should say so on its own pull request).
  - package-ecosystem: uv
    directory: /apps/api
    schedule:
      interval: weekly
      day: monday
      time: "06:00"
      timezone: Europe/Budapest
    cooldown:
      default-days: 7
    groups:
      python:
        update-types: [minor, patch]
    commit-message:
      prefix: api

  # The frontend's npm packages (apps/frontend/package-lock.json), grouped the same way. A change of the API's types
  # is not here: schema.ts is generated from the backend (app-frontend checks the drift).
  - package-ecosystem: npm
    directory: /apps/frontend
    schedule:
      interval: weekly
      day: monday
      time: "06:00"
      timezone: Europe/Budapest
    cooldown:
      default-days: 7
    groups:
      npm:
        update-types: [minor, patch]
    commit-message:
      prefix: frontend
```

`scripts/github-setup.sh` (the new step)

```bash
log "Merging: squash only, auto-merge allowed, the branch deleted after the merge"
# Auto-merge: the deploy bot's pull request (deploy-api.yml) merges itself once the required checks are green.
# The ruleset still decides WHEN: auto-merge only waits for it, it cannot skip a check.
gh api -X PATCH "repos/$REPO" --silent \
  -F allow_squash_merge=true -F allow_merge_commit=false -F allow_rebase_merge=false \
  -F allow_auto_merge=true -F delete_branch_on_merge=true
```

**After the merge (phase F):** the first deploy went through on its own. The image was built in 31 seconds, the bot
opened pull request #9 (`deploy: api 91d9839`, author `app/szino-fi-deploy-bot`, auto-merge on), the 7 checks ran on
it, and the bot's merge put the SHA into both kustomizations (`git log` shows `szino-fi-deploy-bot[bot]` as the
author). The package came out **public** without a click: it is linked to this public repository by the image's
`org.opencontainers.image.source` label and takes its visibility. Checked without logging in, the way the cluster pulls:
`docker logout ghcr.io; docker manifest inspect ghcr.io/szino/feedback-insights-cloud-native/api:<sha>`.

---

## Phase G: metrics, the dashboard, the alerts

### What was done

- **`podmonitor.yaml`**: Prometheus scrapes the api's and the worker's `/metrics` every 30 seconds.
- **`prometheusrule.yaml`**: four alerts: the dead-letter queue, Bedrock retries, no ready worker, 5xx answers.
- **`dashboards/feedback-insights.json`**: the Grafana dashboard, a ConfigMap made by kustomize, labelled for
  Grafana's sidecar.
- **The platform:** Grafana's sidecar looks for dashboards in every namespace (`searchNamespace: ALL`).

All three are in the app's folder: Argo CD deploys the app's monitoring together with the app.

### What GitOps changed

**The helpdesk project's dashboard was Terraform's** (`terraform/app/dashboard.tf`): a ConfigMap written into the
`monitoring` namespace, because Grafana's sidecar looked only there. Here Argo CD may not write into `monitoring` (a
platform namespace, denied in the AppProject), so the sidecar now looks everywhere, and the dashboard is a file next to
the manifests. A change of the dashboard is a pull request; a rollback of a release takes its dashboard back too.

**A PodMonitor, not a ServiceMonitor.** The worker has no Service (nothing calls it); a Service only for the scrape
would be one more object to keep in step. The PodMonitor finds the pods by their labels and the port by its name.

### What the AI part needs here

| Panel or alert                            | From                                                                            | Why it matters                                                                                  |
| ----------------------------------------- | ------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| **Bedrock cost estimate (range)**         | `provider_tokens_total` × the app's list prices (0.078 / 0.312 USD per million) | the model's cost in USD on the dashboard, minutes after it is spent; the bill comes a day later |
| Tokens per minute                         | `provider_tokens_total` by direction                                            | what the bill is made of: output tokens cost four times as much                                 |
| Model call time p50 / p95                 | `provider_call_duration_seconds`                                                | one call tags a batch of up to 10 items: a slow model slows the whole queue                     |
| Model retries, `BedrockRetriesHigh`       | `provider_retries_total` by reason                                              | throttling: the account's quota for the model is too low                                        |
| Items failed, `FeedbackItemsDeadLettered` | `worker_items_total{result="failed"}`                                           | **the dead-letter alert**: SQS gave up after 5 receives; a person has to reprocess the item     |
| `WorkerNotReady`                          | `kube_pod_status_ready` of the worker                                           | the worker's `/readyz` turns 503 after three provider errors in a row: nothing is tagged        |

**Why not the queue's own depth?** The DLQ's message count is a CloudWatch metric of SQS; Prometheus does not have it
without an exporter (one more component with an AWS role). The worker's own counter says the same thing one step
later: the drain moves every dead-lettered message into a `failed` item and counts it. So the alert fires when an item
really failed, not when a message sits in a queue.

### Decisions

| Decision                     | Chosen                                                                      | Rejected, and why                                                                                                  |
| ---------------------------- | --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| Where the dashboard lives    | a ConfigMap in the app's folder, Grafana's sidecar looks in every namespace | Terraform writing it into `monitoring` as in the helpdesk project (two tools deploying one app)                    |
| The scrape                   | one PodMonitor, two named ports                                             | ServiceMonitors (a Service for the worker only for this)                                                           |
| The dead-letter alert        | the worker's `failed` counter                                               | the SQS `ApproximateNumberOfMessagesVisible` of the DLQ (CloudWatch: an exporter, its role, its cost)              |
| Where an alert goes          | nowhere yet: Grafana and Prometheus show it                                 | an Alertmanager receiver (a platform setting; e-mail or Slack would need a secret and an address, not a lab's job) |
| The cost on the dashboard    | tokens × the app's own prices                                               | Cost Explorer (a day late, and not in Grafana)                                                                     |
| The data sources in the JSON | variables (`${prometheus}`, `${loki}`)                                      | fixed uids (Loki's uid is made when Grafana starts: a rebuilt lab would break the panels)                          |

### How to check it (phase H)

```bash
kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80   # Grafana: Dashboards -> Feedback Insights
kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090    # Prometheus: Status -> Targets, Alerts
```

### The code, with its comments

`dashboards/feedback-insights.json` is a Grafana export (generated JSON, 18 panels): named, not shown.

`k8s/apps/feedback-insights/podmonitor.yaml`

```yaml
# Prometheus scrapes the app's /metrics: the api's (port "http") and the worker's (port "health"). A PodMonitor, not
# a ServiceMonitor: the worker has no Service (nothing calls it), and a Service only for the scrape would be one
# more object to keep in step. The platform's Prometheus selects every PodMonitor of every namespace
# (podMonitorSelectorNilUsesHelmValues: false), so no special label is needed.
# /metrics is not under /api: the HTTPRoute does not send it out, only Prometheus inside the cluster reaches it.
apiVersion: monitoring.coreos.com/v1
kind: PodMonitor
metadata:
  name: feedback-insights
spec:
  selector:
    matchExpressions:
      - key: app.kubernetes.io/name
        operator: In
        values: [api, worker]
  podMetricsEndpoints:
    # Each endpoint applies to the pods that HAVE a port of that name: the api has http, the worker health.
    - port: http
      path: /metrics
      interval: 30s
    - port: health
      path: /metrics
      interval: 30s
```

`k8s/apps/feedback-insights/prometheusrule.yaml`

```yaml
# The app's alerts, evaluated by the platform's Prometheus (ruleSelectorNilUsesHelmValues: false: every
# PrometheusRule of every namespace). There is no Alertmanager receiver in this lab: a firing alert shows in
# Grafana (Alerting -> Alert rules) and in Prometheus (/alerts). A receiver (e-mail, Slack) is one setting of the
# platform, the rules would not change.
apiVersion: monitoring.coreos.com/v1
kind: PrometheusRule
metadata:
  name: feedback-insights
spec:
  groups:
    - name: feedback-insights
      rules:
        # The dead-letter queue: SQS gave up on a message after 5 receives, and the worker's drain marked its item
        # "failed". Each one is an item nobody will tag without a person (reprocess it from the admin page).
        - alert: FeedbackItemsDeadLettered
          expr: sum(increase(worker_items_total{namespace="feedback-insights", result="failed"}[15m])) > 0
          labels:
            severity: warning
          annotations:
            summary: "{{ $value | humanize }} feedback item(s) went to the dead-letter queue in 15 minutes"
            description: >-
              The model kept failing on them (5 receives). Look at the worker's logs and the "Model retries" panel;
              once the cause is fixed, reprocess the failed items from the admin page.

        # The model is failing: retries keep coming for 10 minutes (throttling, an outage, a quota too low).
        - alert: BedrockRetriesHigh
          expr: sum(rate(provider_retries_total{namespace="feedback-insights"}[5m])) > 0.2
          for: 10m
          labels:
            severity: warning
          annotations:
            summary: "Bedrock calls are being retried ({{ $value | humanize }} per second)"
            description: >-
              More than one retry every 5 seconds for 10 minutes. Throttling usually means the account's Bedrock quota
              for the model; an error reason points at the model or the region.

        # The worker is up but not ready: its /readyz turns 503 after three provider errors in a row without a retry.
        - alert: WorkerNotReady
          expr: sum(kube_pod_status_ready{namespace="feedback-insights", pod=~"worker-.*", condition="true"}) < 1
          for: 10m
          labels:
            severity: warning
          annotations:
            summary: "No ready worker for 10 minutes: nothing is being tagged"
            description: >-
              kubectl -n feedback-insights describe pod -l app.kubernetes.io/name=worker. Not ready after provider
              errors: the model or its rights (the worker's role). CrashLoop at start: SQS_MAX_RECEIVES against the
              queue's redrive policy, or the database.

        # The api answers with server errors.
        - alert: ApiServerErrors
          expr: |
            sum(rate(http_requests_total{namespace="feedback-insights", status=~"5.."}[5m]))
              / clamp_min(sum(rate(http_requests_total{namespace="feedback-insights"}[5m])), 1e-9) > 0.05
          for: 10m
          labels:
            severity: warning
          annotations:
            summary: "{{ $value | humanizePercentage }} of the api's answers are 5xx"
            description: The "Warnings and errors" panel of the Feedback Insights dashboard shows the logs.
```

`k8s/apps/feedback-insights/kustomization.yaml`

```yaml
# Feedback Insights on the platform: everything of the app that runs in the cluster. Argo CD deploys this folder
# (the platform's ApplicationSet: k8s/apps/<folder> -> Application and namespace "feedback-insights").
# NOT here, on purpose: the namespace (Argo CD creates it), anything cluster-wide (the External Secrets operator and
# the ClusterSecretStore: terraform/app), and any value with the account id in it (they come from Secrets Manager).
#
# The order of a sync (argocd.argoproj.io/sync-wave, lowest first; Argo CD waits until a wave is healthy):
#   -2  the ServiceAccounts, the ExternalSecrets (-> Secrets db, config, admin), the RDS CA ConfigMap
#   -1  the migrate Job (a Sync hook): the schema first, with the secrets already there
#    0  everything else: the api, the worker, the CronJobs
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
# On every object, for kubectl get -l. Not on the selectors: a Deployment's selector cannot be changed later.
labels:
  - pairs:
      app.kubernetes.io/part-of: feedback-insights
    includeSelectors: false
resources:
  - serviceaccounts.yaml
  - externalsecrets.yaml
  - migrate-job.yaml
  - api-deployment.yaml
  - api-service.yaml
  - api-httproute.yaml
  - api-hpa.yaml
  - api-pdb.yaml
  - worker-deployment.yaml
  - cronjob-digest.yaml
  - cronjob-cleanup.yaml
  - podmonitor.yaml # Prometheus scrapes the api and the worker (phase G)
  - prometheusrule.yaml # the app's alerts: the dead-letter queue, the model, the worker, the api (phase G)
# The RDS certificate authorities of eu-west-1 (public certificates, no secret): the app verifies the database's
# certificate with them (DB_TLS_CA_PATH). Not in the image: the app's image knows nothing about AWS.
# Source: https://truststore.pki.rds.amazonaws.com/eu-west-1/eu-west-1-bundle.pem
# A fixed name (no content hash): the one-off create-admin Job (k8s/jobs/create-admin) mounts it too, and that folder
# cannot know the hash. A new bundle (rare) then needs a restart: kubectl -n feedback-insights rollout restart deploy.
configMapGenerator:
  - name: rds-ca
    files:
      - rds-ca/eu-west-1-bundle.pem
    options:
      disableNameSuffixHash: true
      annotations:
        argocd.argoproj.io/sync-wave: "-2"
  # The app's Grafana dashboard, from the JSON file (edit it in Grafana, export, save it in dashboards/). The
  # platform's Grafana loads every ConfigMap labelled grafana_dashboard=1, in any namespace (its sidecar:
  # searchNamespace ALL), so the dashboard ships with the app, in git, like the rest. A fixed name: no pod mounts it.
  - name: feedback-insights-dashboard
    files:
      - dashboards/feedback-insights.json
    options:
      disableNameSuffixHash: true
      labels:
        grafana_dashboard: "1"

# The one image of the app: the api, the worker, the migration and the CronJobs, each with its own command.
# GHCR, not ECR: an ECR address starts with the account id, and this repository is public (notes: phase D).
# newTag: the commit SHA the image was built from; the CI writes it here (phase F). Until the first build there is
# no image, and the pods wait in ImagePullBackOff.
images:
  - name: api
    newName: ghcr.io/szino/feedback-insights-cloud-native/api
    newTag: 91d983985c130f17bce8607093db8bfb9988eaf3
```

`terraform/platform/modules/observability/values/kube-prometheus-stack.yaml` (the new lines)

```yaml
  # Dashboards from ConfigMaps labelled grafana_dashboard=1 in EVERY namespace, not only monitoring: a project ships
  # its dashboard with its app, in git (Argo CD may not write into monitoring, a platform namespace).
  # Any namespace can add a dashboard this way; it shows nothing new: every dashboard reads the same data sources,
  # which already see the whole cluster.
  sidecar:
    dashboards:
      searchNamespace: ALL
```

---

## Phase H: the live test

The whole lab was built once, on 2026-12-23, and fixed where it broke. This section grows with the test; every fix is
its own pull request.

### H1: the build

`./scripts/apply-all.sh` built bootstrap, infra (19m42s), platform and the app root in **49m37s** with one command.
At the end: 5 nodes (2 system, 3 Karpenter), no failing pod, the GitHub values set (`CI_AWS_ENABLED=true`).

### H2, finding 1: the first sync gave up, and did not come back

| When                   | What happened                                                                                        |
| ---------------------- | ---------------------------------------------------------------------------------------------------- |
| platform built         | Argo CD starts, the ApplicationSet makes the Application, the first sync starts (wave -2)            |
| app root still running | the ExternalSecret `db` fails: `could not get secret data from provider` (the secret comes with RDS) |
| a few minutes later    | Argo CD's default retry (5 tries) is used up: the sync is `Failed`, nothing past wave -2 exists      |
| about 10 minutes later | RDS is ready, `feedback-insights/db` exists, the ExternalSecret syncs (`secret created`)             |
| and then               | **nothing**: the Application stays `OutOfSync`, no migration, no pods                                |

The prediction of phase D ("the first sync fails and a later one succeeds") was wrong. **Automated sync never retries a
failed sync of the same commit on its own**: only a new commit, a sync by hand, or the `retry` of the sync policy start
another one. The default retry was spent in the first minutes, long before RDS was ready.

**Unblocked by hand** (a sync is an `operation` written into the Application; the ApplicationSet does not touch that
field):

```bash
kubectl -n argocd patch application feedback-insights --type merge \
  -p '{"operation":{"initiatedBy":{"username":"szino"},"sync":{"syncStrategy":{"hook":{}}}}}'
```

`Succeeded` in about a minute: the `migrate` Job (wave -1) finished in 11 s, the api and the worker started 16 s after
it. That one sync proved the GHCR pull, the `restricted` pod security level, MySQL over TLS with the CA bundle, and Pod
Identity with `automountServiceAccountToken: false` (the worker is ready only after its start check read the queue's
redrive policy through its role). The two api pods landed on two nodes in two zones.

**The fix:** a `retry` in the platform's ApplicationSet: 10 tries, 10 s doubling up to 3 minutes, about 20 minutes in
all. That covers a fresh lab's RDS. To the template too: every project with an AWS dependency built after the platform
meets this.

| Decision                    | Chosen                                      | Rejected, and why                                                                                                          |
| --------------------------- | ------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| Getting past the first sync | `retry` in the ApplicationSet's sync policy | `apply-all.sh` syncs by hand after the app root (a script step GitOps should not need; a rebuilt cluster would fail again) |
| How long                    | about 20 minutes                            | `limit: -1`, retry for ever (a real error would retry silently instead of showing up as `Failed`)                          |

`terraform/platform/modules/gitops/charts/gitops-apps/templates/applicationset.yaml` (the new lines)

```yaml
        # A failed sync is tried again, for about 20 minutes: 10 s, 20 s, 40 s, ... then every 3 minutes, 10 times.
        # Argo CD's own default (5 tries in a few minutes) is too short for a fresh lab: an app's first sync can
        # wait on something Terraform is still building (Feedback Insights, live test: its ExternalSecret db
        # failed until RDS was ready, about 10 minutes, and the sync gave up). Automated sync never retries a
        # failed sync of the same commit on its own: without this, only a new commit or a sync by hand helps.
        retry:
          limit: 10
          backoff:
            duration: 10s
            factor: 2
            maxDuration: 3m
```

### H3, H4: the admin, the frontend, the first import

- `kubectl apply -k k8s/jobs/create-admin`: `admin created` in 4 s (the one-off Job, the `admin` Secret, TLS).
- `gh workflow run deploy-frontend.yml`, approved in the browser: build, S3, CloudFront in 46 s (the frontend role
  through GitHub OIDC, the `production` environment).
- The login worked through the whole chain: CloudFront → VPC origin → internal NLB → Envoy → api → RDS.
- **No CSP error** in the browser console. The two messages there are not errors: `401` from `/api/auth/me` (the
  frontend asks for a session before the login) and React Router's `No HydrateFallback element` warning (an app
  detail, nothing to do with the platform).
- The headers, checked with `curl -sSI`: the CSP, HSTS (one year), `nosniff`, `DENY` and the referrer policy on the
  API's answers, even on an error; `index.html` with `cache-control: no-cache`. The `405` there is `curl -I`'s HEAD
  request: the API's GET routes do not take HEAD.
- The sample (`feedback.csv`, 4000 rows, 587 KB) imported through the UI: 4000 new, 0 duplicate, 0 invalid.

### H4, H5: the real AI tagging, the dashboard

The worker tagged with **Amazon Nova Lite** through Pod Identity: no key anywhere. Per batch of 10: about 3.5 s,
about 1870 input and 740 output tokens, `stopReason: tool_use` (the forced tool: structured tags), `retried: 0`.
So 4000 items take about 25-40 minutes with one worker, and cost about **0.15 USD**: a third of phase B's 0.42 USD,
which was scaled from the app's 500-row eval (its calls carried more context per row). The bill decides (H12).

The dashboard appeared on its own (the ConfigMap in the app's namespace, Grafana's sidecar looking in every
namespace). Its cost panel showed 0.021 USD after 568 items: 0.15 USD for 4000, the same as the logs.

### H5, finding 2: every API request was labelled `route="unmatched"`

The api's `/metrics` had only `http_requests_total{method="GET",route="unmatched",status="200"}`: no `/readyz`, no
`/api/auth/me`. The latency panel by route had one line. The app's own test was green.

**Why the test missed it:** the app labels a request with the template of the route that matched it. It walked the
app's route list, and since FastAPI 0.16x an `include_router` adds one wrapper (`_IncludedRouter`, no `path`) instead of
copying the routes, so every real route fell through to "unmatched". The test added its routes to the app directly,
the one case that still worked.

**The fix (in the app):** the label comes from `scope["route"]`, the route the router actually matched, plus the
router's prefix (the part of the real path in front of what the route's own pattern matches). A new test includes a
router with a prefix, as the app does: it failed on the old code (1 failed, 10 passed) and passes on the new.

**And the dashboard:** "Items failed" and "API 5xx share" showed `No data` until the first failure (a counter has no
series before it): `or vector(0)` makes them 0.

**The deploy of this fix is itself a test:** the merge changes `apps/api`, so `deploy-api` builds a new image, the bot
opens its pull request, the checks run, it merges, and Argo CD rolls the api and the worker over, in the middle of
the tagging. The worker's in-flight messages must come back after the visibility timeout.

`apps/api/src/feedback_insights/middleware.py` (the new function)

```python
def _route_template(scope: Scope) -> str:
    """The route's template (/api/feedback/{item_id}), never the raw path: a
    metric label per raw path would be one time series per feedback id.

    The router writes the matched route into the scope (scope["route"]). Since
    FastAPI 0.16x an included router keeps its own routes, so that route's
    path is relative to its router (/feedback/{item_id}, without /api): the
    prefix is the part of the real path in front of what the route's own
    pattern matches. The app's prefixes have no parameters, so it is plain text.
    No route (a 404, or a 405 that matched no method) -> "unmatched".
    """
    route = scope.get("route")
    template = getattr(route, "path", None)
    pattern = getattr(route, "path_regex", None)
    if not isinstance(template, str) or pattern is None:
        return "unmatched"
    path: str = scope["path"]
    for start in range(len(path)):
        if (start == 0 or path[start] == "/") and pattern.match(path[start:]):
            return path[:start] + template
    return "unmatched"
```

### H6: the real client IP

`curl` to `/api/auth/me` through CloudFront, then the api's log: `"ip": "89.x.x.x"`, the machine's public address
(the same as `checkip.amazonaws.com`), not a `10.0.x.x` of the VPC origin, the NLB or Envoy. The app's default
`TRUSTED_PROXY_CIDRS` (private and loopback ranges) was enough: it walks `X-Forwarded-For` from the right, skips the
trusted hops, and stops at the first address outside them. No VPC range had to go into git. The per-IP login limit
(20 in 15 minutes) therefore counts real clients, not one shared proxy address.

### H7: a big upload

A file of **50 000 rows, 7.3 MB** (the app's generator: `generate --count 50000`, seed 42) through the UI, as a
**dry run** only: 46 000 new, 4000 already imported (the same seed: the first 4000 are the sample), 0 invalid, in
**1.9 s** (`POST /api/imports`, `durationMs: 1913.7`). The whole path takes the body; CloudFront's 30-second origin
timeout is far away, so `origin_read_timeout` stays at its default: measured, not guessed. Not run: the real import
of the 46 000 rows (about 1.7 USD of tagging). The dry run reads and validates every row the same way, so the path and
the body size are what it measured.

### H8: the load test

k6 inside the cluster (in `default`: the app's namespace is `restricted`, k6's image is not built for it), 50 virtual
users for 4 minutes against `GET /api/feedback?pageSize=100`, signed in with a session cookie taken through
CloudFront (the value never printed):

| Measure                    | Value                                                |
| -------------------------- | ---------------------------------------------------- |
| requests                   | 24 001, about 100 per second                         |
| failed                     | **0**                                                |
| response time avg / median | 500 ms / 435 ms                                      |
| p90 / p95 / max            | 826 ms / 988 ms / 2.95 s                             |
| data                       | 1.0 GB (a page of 100: about 43 KB)                  |
| the HPA                    | 2 → **6** pods, CPU 263 % of the request at the peak |

Zero errors while the HPA added four pods: readiness kept new pods out of the traffic until they could answer. At 6
pods (the ceiling) the CPU was still 110 % of the target: the api is CPU-bound on these pages, so the latency grew.
For real traffic the answers would be a higher `maxReplicas` (and then Karpenter), smaller pages or a cache; for a lab
the ceiling is on purpose. **Karpenter did not start a node here:** 6 × 200m fitted on the two existing ones, and
Karpenter acts only on a pending pod.

**A wrong comment found:** `api-deployment.yaml` said "never two pods on one node". `maxSkew: 1` means two nodes may
differ by **at most one** pod: 2 pods sit on 2 nodes, 6 pods 3 + 3. The rule worked; its description was wrong, and is
fixed (and so is this phase E claim).

### H9: a node killed under traffic

The node with the worker and three api pods was terminated with `aws ec2 terminate-instances`, no drain, while a loop
asked `/api/auth/me` through CloudFront once a second for 150 seconds.

| After   | What happened                                                                                              |
| ------- | ---------------------------------------------------------------------------------------------------------- |
| 0 s     | the pods on the node `Terminating`; their replacements `Pending`                                           |
| 1 s     | the worker runs on another node (ready at 16 s)                                                            |
| 0-25 s  | the three api pods stay `Pending`: the other node already had three, and the spread allows no fourth there |
| 26-32 s | **Karpenter started three new spot nodes**, one per pod                                                    |
| 41-63 s | all three new api pods ready                                                                               |

**From outside: 150 of 150 answers were the expected `401`. Nobody noticed.** The node also held Argo CD's server,
repo server and Redis, Grafana, kube-state-metrics and `loki-0`: all came back; `loki-0` (a StatefulSet on an EBS
volume) in the same zone, because a volume is tied to its zone, so Karpenter started the node there. All Karpenter
nodes were spot, of mixed types (`t8i.medium`, `m8azn.medium`): Karpenter takes what is cheap and available.

The shutdown was graceful: Bottlerocket tells the kubelet, the pods end `Completed`. **The price of the spread:** a
node per pending pod. Kept, because the alternative (`ScheduleAnyway`) would let two api pods share a node at 2
replicas, the helpdesk lesson; **consolidation** took the extra nodes back once the HPA scaled down: the worker was
moved by it at 14:52 (`SIGTERM`, `worker stopped` in 2 s), unasked.

### H5 again: the tagging survived two worker replacements

`select status, count(*) from feedback` after it: **`{'done': 4000}`**. The worker was replaced twice while tagging,
once by the deploy of the metrics fix, once by the killed node. Nothing was lost and nothing failed: what a stopped
worker had in hand came back after the visibility timeout and was tagged by the next one. That is the queue and its
dead-letter queue doing their job.

### H10: the model refused, on purpose

**First try, the model id:** `kubectl patch secret config` with a wrong `BEDROCK_MODEL_ID`, then a restart of the
worker. The worker still read `v1:0`: **External Secrets wrote the right value back at once.** It watches the Secrets
it owns, not only every hour: Secrets Manager is the source, the cluster a mirror, like git for Argo CD.

**Second try, the rights:** an explicit deny on the worker's role (`aws iam put-role-policy ... h10-deny-bedrock`,
`Deny bedrock:InvokeModel`), and 10 items reprocessed from the admin page:

- every call: `AccessDeniedException ... with an explicit deny in an identity-based policy`, from the session
  `assumed-role/feedback-insights-worker/eks-feedback-i-worker-...`: Pod Identity's;
- the app marked it `retryable: false` (no retry inside the call; the message goes back to the queue);
- `provider unavailable, inARow: 3`: the worker turned **not ready** (`0/1`), its `/readyz` answered 503.

The deny was removed before the teardown. **Not waited for:** the five receives (about 10 minutes) after which SQS
moves the messages to the dead-letter queue, the drain's `failed`, and the two alerts (`FeedbackItemsDeadLettered`,
`WorkerNotReady`). Szino ended the test there; the alert rules are in Prometheus, firing on a real failure is not yet
shown. An open point for a next run.

### H11: the teardown

`./scripts/teardown.sh`: **19m52s**, then `./scripts/cost-guardian.sh destroy` (11 resources). Checked by hand, each
service asked directly: 0 instances, 0 NAT gateways, 0 RDS instances, 0 CloudFront distributions, 0 EKS clusters, 0
Elastic IPs. The 61 resources the tagging API still listed were deleted ones (that API forgets slowly). The GitHub CI
was switched off by the teardown's first step. Left in the account: the IAM OIDC provider for GitHub, there before
this project (free; whether the teardown should remove it is for the template).

### H12: the bill

Cost Explorer, the next day, for 2026-12-23 (the whole live test: about 3 hours of the lab, from the first apply to the
end of the teardown):

| Service                  | USD       | What it is                                                                  |
| ------------------------ | --------- | --------------------------------------------------------------------------- |
| EC2 - Other              | 0.899     | the NAT gateway (hours and the images through it), EBS volumes, public IPv4 |
| EC2 - Compute            | 0.282     | the two system nodes and the Karpenter spot nodes                           |
| EKS                      | 0.187     | the control plane                                                           |
| **Bedrock**              | **0.132** | the model: 4000 items tagged, the deny test's refused calls cost nothing    |
| Elastic Load Balancing   | 0.050     | the Gateway's internal NLB                                                  |
| RDS                      | 0.026     | MySQL `db.t4g.micro`                                                        |
| VPC                      | 0.010     | the CloudFront VPC origin's network side                                    |
| ECR, Secrets Manager, S3 | 0.005     | an empty repository, three secrets, the frontend and the state              |
| **All**                  | **1.59**  |                                                                             |

**Against the estimate:** about 0.41 USD per hour × 3 hours + about 0.15 USD of Bedrock + 0.2-0.4 USD of images
through the NAT = **1.6-1.8 USD**; the bill is **1.59 USD**, at the low end. Bedrock came out at 0.132 USD, below the
0.15 USD the dashboard and the logs estimated: the app's prices (`BEDROCK_PRICE_*`) are a little higher than the bill's.
Phase B's first estimate for the tagging (0.42 USD, scaled from the app's 500-row eval) was almost three times too high.

**The NAT gateway is the biggest item:** EC2 - Other is 57 % of the day. Every image every node pulls (the platform's,
GHCR's) goes through it, and its hours run from the first to the last minute. A lab that runs longer would look at VPC
endpoints for ECR and S3, or a NAT instance; for 3 hours it is not worth the complexity.

Cost Explorer can still add late items for a day or two (the EKS line covers less than the cluster's hours): the total
may grow by cents.

The command (`sort` by the amount needs the tab between the columns: service names have spaces):

```bash
aws ce get-cost-and-usage --time-period Start=2026-12-23,End=2026-12-24 --granularity DAILY --metrics UnblendedCost \
  --group-by Type=DIMENSION,Key=SERVICE \
  --query 'ResultsByTime[0].Groups[?to_number(Metrics.UnblendedCost.Amount) > `0.001`].[Keys[0], Metrics.UnblendedCost.Amount]' \
  --output text | sort -t$'\t' -k2 -rn
```

### The live test in numbers

| Step                    | Result                                                                                 |
| ----------------------- | -------------------------------------------------------------------------------------- |
| the build               | 49m37s, one command                                                                    |
| the first sync          | stuck on RDS; fixed with a `retry` (PR #13), applied live                              |
| the admin, the frontend | 4 s; 46 s (with the approval)                                                          |
| the browser             | the login, no CSP error, every header, 4000 rows imported                              |
| the AI                  | 4000 of 4000 tagged, about 0.15 USD (a third of the estimate)                          |
| the route label         | every request `unmatched`: fixed in the app (PR #14), deployed by GitOps while tagging |
| the client IP           | the real public address                                                                |
| a 7.3 MB upload         | 1.9 s (dry run)                                                                        |
| the load test           | 24 001 requests, 0 errors, the HPA 2 → 6                                               |
| a node killed           | 150 of 150 answers, Karpenter replaced it in 26-32 s                                   |
| the model refused       | not ready after 3 errors; External Secrets undid a hand edit                           |
| the teardown            | 19m52s, nothing left that costs money                                                  |

### To the template

What this project found that every project on the template would meet:

| What                                                                   | Why                                                                                     |
| ---------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| the ApplicationSet's `retry` (about 20 minutes)                        | a first sync that waits for Terraform gives up for good with Argo CD's default (H2)     |
| `set -o pipefail` (or `shell: bash`) in the CI's kustomize step        | a failing kustomize went green (phase E)                                                |
| an empty `ecr_repositories` allowed                                    | a project on GHCR needs no ECR; the `ecr-push` policy breaks on an empty list (phase D) |
| Grafana's sidecar in every namespace                                   | a project's dashboard ships with its app, in git (phase G)                              |
| `pod-security.kubernetes.io/enforce: restricted` on project namespaces | a project cannot lower it from git (phase E)                                            |
| `external-secrets` in the AppProject's denied namespaces               | an app folder of that name could deploy into the operator's namespace (H2)              |
| the teardown and the GitHub OIDC provider                              | left behind; on purpose or a gap? (phase B, H11)                                        |
| the cost guardian's AI summary                                         | still to check whether it ever worked (`estimated: true`); off here                     |

---

## Phase I: the wrap-up

### What was done

- **The bill** went into H12: 1.59 USD for the whole live test, within the estimate.
- **The README** (rewritten in the H wrap-up) got the measured cost.
- **The template's list** is in "Phase H, To the template": eight points, brought over in the template's own pull
  request, together with the link to this project in the template's README.
- **Left for a next run** (not run live, so not written as done): an `app-check.sh` that runs the checks of the README's
  step 7 in one command; the dead-letter alert seen firing (H10 stopped before the five receives).

### What this project showed, against the helpdesk project

| Question                      | Helpdesk                                                      | Feedback Insights                                                            |
| ----------------------------- | ------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| Who changes the cluster       | a pipeline (GitHub Actions → CodeBuild in the VPC, `kubectl`) | Argo CD inside the cluster; the CI only writes a commit                      |
| A rollback                    | the pipeline again, or `kubectl rollout undo` by hand         | `git revert` of the bot's commit                                             |
| Rights outside the cluster    | a deploy role with an EKS access entry, a namespace Role      | none                                                                         |
| The migration                 | a Job the pipeline ran before the rollout                     | a Sync hook in wave -1, kept by Argo CD on every sync                        |
| Account-specific values       | filled in at deploy time (CodeBuild knew the account)         | Secrets Manager under fixed names, External Secrets; the image on GHCR       |
| A hand edit in the cluster    | stays until the next deploy                                   | undone by Argo CD (`selfHeal`) or External Secrets, at once                  |
| The first deploy in a new lab | the pipeline ran when asked                                   | the first sync waits for Terraform's resources: it needs a `retry` (H2)      |
| An outside paid service       | none                                                          | Bedrock: Pod Identity, a queue and a dead-letter queue, a cost panel, alerts |
| The bill of the live test     | about 1.00 USD                                                | 1.59 USD (RDS, Bedrock, a longer test)                                       |

## Frozen (2026-12-31)

The project is finished as it was tested live. The template kept improving after it (with Dishpatch, the AIOps
platform's project: outside outages, an internal Gateway's smoke test, `ui.sh urls`, the deploy bot's guide, and
more); those changes are not merged here, because a merge is only honest with a new live test after it. The README's
"Frozen" note says so and how to bring it up to date. Nothing else changed.

## Brought up to the template (2027-01-02)

The platform's files came from the template as it was at `b28010c`. Since then the template learned from the later
projects (13 commits); this step brings those changes here, **without a live test**. The state that was tested live
(2026-12-23) is the commit `b319ffe`; the README names both versions until the next live test.

### How, and why not `git merge`

The repository was made with GitHub's "Use this template": its first commit has the template's files, but not its
history. The two repositories share no commit, so `git merge upstream/main` refuses ("unrelated histories"; the
"Frozen" note of 2026-12-31 was wrong about that). The first commit is identical to the template's `b28010c`, so a
three-way merge with that commit as the common ancestor works, and that is what was done here.

The next update takes only what is new in the template since `844c1a9`, as a patch:

```bash
git remote add upstream https://github.com/SziNo/eks-platform-template.git   # once
git remote set-url --push upstream DISABLED                                  # never push to the template
git fetch upstream && git switch -c template-update
git diff 844c1a9 upstream/main -- . ':!docs' ':!README.md' | git apply -3    # -3: a conflict gets the usual markers
git rev-parse --short upstream/main                                          # write it here: the next starting point
```

`docs/` and `README.md` are left out: the template's learning material stays in the template, this repository keeps
only its own documents. An ordinary squash merge is fine for the pull request: the starting point is written down
here, not kept in git's history.

### Going back to the tested version

The tested version is the commit `b319ffe` (2026-12-23's live test; after the test only documents, comments and pinned CI actions changed). Nothing is lost:
it stays in `main`'s history.

- **Only to build it:** `git switch -c tested b319ffe`, then the README's walkthrough from that branch. Argo CD still
  reads `k8s/apps` from `main`: that folder's manifests are the same in both versions.
- **To take the update back on `main`:** the update is one squashed commit, so one revert, in a pull request:

```bash
git switch main && git pull --ff-only && git switch -c back-to-tested
git log --oneline -5                  # find the update: "Platform brought up to eks-platform-template 844c1a9"
git revert <its hash>
```

### What changed

| Part                    | Change                                                                                                                        |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| `apply-all.sh`          | a failed apply caused by an outside server can be tried again; every ExternalSecret reads its secret again after the app root |
| the platform root       | Karpenter, observability and Argo CD wait for the LB controller (its webhook refused Services before it was ready)            |
| `pod-identity-role`     | waits 20 seconds after a new association, so the first pod already gets its AWS credentials                                   |
| the ApplicationSet      | a failed sync is retried without a count limit (was 10 tries)                                                                 |
| the AppProject          | `extra_denied_namespaces`: no app may deploy into `external-secrets`                                                          |
| Argo CD                 | with observability on: its metrics, and two alerts (an app not synced or not healthy for 30 minutes)                          |
| Karpenter               | `excluded_instance_sizes` can be set (optional; the default is what it was)                                                   |
| `smoke-test.sh`         | calls an internal Gateway from a pod, with a timeout                                                                          |
| `teardown.sh`           | removes the network interfaces the VPC CNI leaves and EKS's own security group, which blocked the VPC's delete                |
| `leftovers.sh`, `ui.sh` | new: what is left in AWS, asked service by service; Grafana, Argo CD and the addresses                                        |
| the CI                  | `external-charts` renders every outside chart with our values (not a required check)                                          |
| ECR                     | `ecr_repositories = []` is allowed now: the unused repository can go                                                          |
| the frontend            | `minimatch` 11.0.31 (a moderate Dependabot alert; a development dependency)                                                   |

Kept as this project's own in the shared scripts: the app root's checks before the build (the same OIDC subject, an
internal Gateway, GitOps on), its outputs in the summary, its prices in `cost-estimate.sh`, its required checks in
`github-setup.sh`, and its resources in the teardown's last report (the SQS queues).

### What the next live test must show

1. `apply-all.sh` from an empty account, with no step by hand between the roots.
2. The app's first sync passes by itself once RDS is ready, with no `patch` by hand (last time the sync gave up).
3. `smoke-test.sh` passes with the internal Gateway ("called from a pod").
4. Prometheus shows `argocd_app_info`, and the rules `ArgoCdAppNotSynced` and `ArgoCdAppUnhealthy` are loaded.
5. The app itself: the README's walkthrough, the sign-in, a deploy through the bot.
6. `teardown.sh` runs to the end with no delete by hand, and `leftovers.sh` says none everywhere (the account's GitHub
   OIDC provider may stay).

After it: the README's table of two versions becomes one line, with the new date and hash.
