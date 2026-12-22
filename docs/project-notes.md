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
