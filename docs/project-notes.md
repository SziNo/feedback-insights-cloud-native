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
