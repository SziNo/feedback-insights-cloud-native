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
