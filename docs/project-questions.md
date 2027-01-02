# Check questions: feedback-insights-cloud-native

The check questions of every phase, with their answers. Try to answer before opening one. Where the first answer was
wrong, a line "**The trap**" says what it missed. The notes of each phase are in
[project-notes.md](project-notes.md).

**The focus of this project.** Two things set it apart from the helpdesk project: **GitOps** (Argo CD pulls from git;
the helpdesk project pushed with GitHub Actions and CodeBuild) and **AI** (the worker calls a paid model through
Bedrock). So most questions ask how something differs because of them: what GitOps changes against a pipeline that
deploys, and what a model call means for rights, cost, failures and data. The project's other specific parts get the
same treatment: the queue and its dead-letter queue, MySQL with TLS, and the two paths in (the frontend from S3, the API
through the internal Gateway). Phase I ends with a "helpdesk vs Feedback Insights" block.

## Contents

1. [Phase 0: the repository](#1-phase-0-the-repository)
2. [Phase A: the app in apps/](#2-phase-a-the-app-in-apps)
3. [Phase B: GitHub settings, the tfvars, the cost](#3-phase-b-github-settings-the-tfvars-the-cost)
4. [Phase C: the app's AWS parts](#4-phase-c-the-apps-aws-parts)
5. [Phase D: the account id, the scripts](#5-phase-d-the-account-id-the-scripts)
6. [Phase E: the app's manifests](#6-phase-e-the-apps-manifests)
7. [Phase F: the deploy](#7-phase-f-the-deploy)
8. [Phase G: metrics, the dashboard, the alerts](#8-phase-g-metrics-the-dashboard-the-alerts)
9. [Phase H: the live test](#9-phase-h-the-live-test)
10. [Phase I: the wrap-up, helpdesk vs Feedback Insights](#10-phase-i-the-wrap-up-helpdesk-vs-feedback-insights)
11. [Brought up to the template](#11-brought-up-to-the-template)

## 1. Phase 0: the repository

Notes: "Phase 0: the repository"

**1.1** Why does this repository not keep the template's guides and notes, when they came with the copy?

<details><summary>Answer</summary>

The platform's material keeps changing. One copy, in the template, is kept up to date; a second copy here would fall
behind. This repository links to it instead and keeps only its own notes and questions.

</details>

**1.2** You run `git merge template/main` to bring in a template update. What comes back that should not?

<details><summary>Answer</summary>

The removed learning material (`docs/guides/`, `docs/notes.md`, `docs/eks-jogosultsagok.md`): for git it is part of
the template's history. Remove it again before the commit, or use `git cherry-pick` for single changes.

</details>

**1.3** Why is the commit e-mail set per repository, and to what?

<details><summary>Answer</summary>

To the GitHub noreply address (`<id>+<login>@users.noreply.github.com`). Every commit of a public repository shows
its author's e-mail; the noreply address keeps a private one out of the history. Set before the first commit, because
a published commit cannot be changed without rewriting the history.

</details>

## 2. Phase A: the app in apps/

Notes: "Phase A: the app in `apps/`"

**2.1** Why `git archive` and not `cp -r ../feedback-insights/apps .`?

<details><summary>Answer</summary>

`git archive` takes only the files git tracks at one commit. `cp -r` would also bring what is ignored there:
`node_modules/`, `.venv/`, caches, a local `.env`, maybe a build. The copy is then exactly one known commit (`8e22809`).

</details>

**2.2** Why does `app-ci.yml` have no `paths: apps/**` filter, when a Terraform-only change does not touch the app?

<details><summary>Answer</summary>

Its jobs are required checks. A workflow filtered out by `paths` does not run at all, so the check never reports, and
the pull request waits for it for ever. Two minutes of CI on every pull request is the cheaper side.

</details>

**2.3** Why is the app's `lint` job left out of `app-ci.yml`?

<details><summary>Answer</summary>

It ran actionlint and zizmor on the workflows, which `terraform-pr.yml`'s `workflow-lint` already does here. The
frontend's own lint (ESLint, Prettier on the code) stays in `app-frontend`.

</details>

**2.4** What would `core.autocrlf` (or any line-end normalisation) break in this repository, and what prevents it?

<details><summary>Answer</summary>

A test regenerates the sample CSV files and compares them byte for byte with the committed ones; `broken.csv` holds
invalid UTF-8 on purpose. A line-end change on checkout would fail the test or "fix" the broken file. `.gitattributes`
marks `apps/api/sample-data/*.csv` as `-text`, so git never touches them.

</details>

**2.5** The app's smoke test passed in its own repository, but `app-image` failed here at once. Why, and why did
the `diff` of the file lists ("same files") not catch it?

<details><summary>Answer</summary>

The script reached outside `apps/`: `$(dirname "$0")/../../../compose` is the app repository's root folder
`compose/`, which was not copied. The `diff` compared only the files under `apps/`, so it proved the copy was complete,
not that nothing in `apps/` depends on a file outside it. A search for `../../..` in the scripts finds such paths. The
config now sits next to the script.

</details>

## 3. Phase B: GitHub settings, the tfvars, the cost

Notes: "Phase B: GitHub settings, the tfvars, the cost"

**3.1** Why were the tfvars written before `github-setup.sh` was run, when the script needs no AWS access?

<details><summary>Answer</summary>

The script reads `region` and `project_name` from `terraform/infra/terraform.tfvars` for the repository variables
`AWS_REGION` and `PROJECT_NAME`. Without the file it skips that step with a warning, and it would have to run twice.

</details>

**3.2** Why only one ECR repository, `api`, when the app has a backend and a frontend?

<details><summary>Answer</summary>

One image runs every backend part: the api, the worker and the Jobs (`migrate`, `digest`, `cleanup`), each with a
different command. The frontend is not a container at all: it is built into static files and served from S3 through
CloudFront.

</details>

**3.3** `aws iam list-open-id-connect-providers` returned 1. What does `create_github_oidc_provider = false` do then,
and what would `true` do?

<details><summary>Answer</summary>

`false` looks the existing provider up and the CI roles trust it. `true` would try to create a second one for the same
URL, which IAM refuses: there can be only one provider per URL in an account. First it was checked that the existing
one is GitHub's (its ARN ends with `token.actions.githubusercontent.com`), not someone else's.

</details>

**3.4** The `sub` prefix is `repo:SziNo@91330415/feedback-insights-cloud-native@1505709545`. What do the numbers
protect against?

<details><summary>Answer</summary>

They are the owner's and the repository's ids, which never change. If the repository were deleted and a new one made
with the same name, it would get a new id, so its tokens would not match the CI roles' trust policy. With names only,
the new repository would inherit the right to assume the roles.

</details>

**3.5** The estimate says 0.388 USD/h, about 9.3 USD a day. What is missing from it, and which part is the biggest
one-off cost of the live test?

<details><summary>Answer</summary>

The script counts only the platform. Missing: RDS (about 0.02 USD/h), Secrets Manager, SQS, CloudFront, S3 and ECR (cents),
and Bedrock. Tagging all 4000 sample rows with Nova Lite costs about 0.42 USD once (the 500-row test cost 0.052 USD),
more than the images through the NAT per build (0.19-0.43 USD).

</details>

## 4. Phase C: the app's AWS parts

Notes: "Phase C: the app's AWS parts (`terraform/app`)"

**4.1** The helpdesk project's `terraform/app` had a `deploy.tf` with a CodeBuild project, a `github_deploy` role and an
EKS access entry. Why does this project need none of them?

<details><summary>Answer</summary>

The helpdesk project **pushed**: GitHub Actions started a CodeBuild build inside the VPC that ran `kubectl` against the
cluster, because the cluster's API answers only one IP. Something outside the cluster needed rights on it. Here Argo CD
runs **inside** the cluster and **pulls** the manifests from git. The CI only writes a commit; nobody outside holds any
right on the cluster, so there is no deploy role to steal or misconfigure.

</details>

**4.2** The External Secrets operator and the `ClusterSecretStore` are in Terraform, the `ExternalSecret`s will be in
git. Why the split, and what decides it?

<details><summary>Answer</summary>

The template's Argo CD AppProject allows no cluster-wide object from git except a Namespace. The operator brings CRDs,
and a `ClusterSecretStore` is cluster-wide: both are the platform's side, so Terraform. An `ExternalSecret` is a
namespaced object of the app: it belongs in git with the app's other manifests, where Argo CD keeps it in sync.

</details>

**4.3** Why does Terraform generate the database password, when the helpdesk project let RDS do it
(`manage_master_user_password`)? What is given up?

<details><summary>Answer</summary>

RDS keeps its own password in a secret with a random name (`rds!db-<uuid>`), so the ExternalSecret would need its ARN,
and the ARN holds the account id: it cannot go into a public git repository. Terraform's password goes into a secret
with a fixed name (`feedback-insights/db`), which git can name. It stays out of the plan and the state (ephemeral,
write-only). Given up: RDS's automatic rotation. A rotation is now `db_password_version` + 1 and an apply.

</details>

**4.4** What would go wrong without `replace_triggered_by = [aws_db_instance.this.id]` on the secret's version?

<details><summary>Answer</summary>

A write-only value is not in the state, so Terraform cannot see it drift. If the database were replaced, RDS would get
the new apply's password, but the secret's version would not be written again (its version number did not change):
the app would read the old password and fail to connect. With the trigger the version is rebuilt in the same apply, with
the same ephemeral value.

</details>

**4.5** The worker's policy allows `bedrock:InvokeModel` twice: on the inference profile, and on
`arn:aws:bedrock:*::foundation-model/amazon.nova-lite-v1:0` with a condition. Why both, and what does the condition
prevent?

<details><summary>Answer</summary>

`eu.amazon.nova-lite-v1:0` is a cross-region profile: Bedrock forwards the call to the model in one of four EU regions,
and checks the right on the profile **and** on the model in the region it picked. Without the second statement the call
fails with `AccessDenied`. The condition `bedrock:InferenceProfileArn` = our profile allows the model only through the
profile: a direct call (with no routing, in any region) is denied.

</details>

**4.6** How does the worker authenticate to Bedrock, and why does the api get no AWS rights at all?

<details><summary>Answer</summary>

Pod Identity: the worker's ServiceAccount is associated with an IAM role, and boto3 gets temporary keys from the Pod
Identity agent. There is no API key to store, leak or rotate. The api never calls SQS or Bedrock: the dispatcher that
sends the messages runs in the worker. A role it does not need would only widen what a hole in the api could reach.

</details>

**4.7** The main queue keeps a message for 1 day, the dead-letter queue for 14. Why not the same on both?

<details><summary>Answer</summary>

In a standard queue a message keeps its **original** enqueue time when SQS moves it to the DLQ. With the same retention,
a message that failed late would expire in the DLQ almost at once, and the drain would never mark its item `failed`. So
the DLQ gets the maximum. The main queue can be short: an item stuck for 30 minutes (`QUEUE_STALE_MINUTES`) gets a new
message anyway.

</details>

**4.8** Why does the AI tagging go through a queue at all, instead of running when the import request comes in?

<details><summary>Answer</summary>

A model call is slow, can be throttled and costs money. In the request it would hold the web request (and CloudFront's
30-second origin timeout) for every row of an import. Through SQS the import returns at once; the worker tags at its own
pace, retries a failing call (the message comes back after the visibility timeout) and gives up after 5 receives into
the DLQ. One bad row cannot block the others, and a model outage does not take the web app down.

</details>

**4.9** Two values in `outputs.tf` contain the account id: the queue URL and (later) the image address. Why is this a
GitOps problem, when it was none in the helpdesk project?

<details><summary>Answer</summary>

With GitOps the cluster's desired state is **all in git**: the worker's environment and the Deployment's `image:` are in
manifests that Argo CD reads from a public repository. The helpdesk project's deploy ran in CodeBuild, which knew the
account and filled the values in at deploy time; git never saw them. Phase D decides how to keep them out of git.

</details>

**4.10** Why our own response headers policy instead of AWS's `Managed-SecurityHeadersPolicy`?

<details><summary>Answer</summary>

The managed policy has HSTS, `nosniff`, a frame option and a referrer policy, but **no Content-Security-Policy**. The CSP
is the main defence against injected script: it tells the browser to load script, styles and `fetch()` targets only
from our own origin. The app was built for it (no inline script, nothing from another origin), so a strict `'self'`
policy fits.

</details>

## 5. Phase D: the account id, the scripts

Notes: "Phase D: keeping the account id out of git, the scripts"

**5.1** `feedback-insights/config` holds nothing secret (queue URLs, numbers, a model id). Why is it in Secrets Manager?

<details><summary>Answer</summary>

The queue URLs contain the account id, and with GitOps the pods' configuration is in git, a public repository. External
Secrets is the one path this project has from Terraform's values into the pods without git. A bonus: the values that
must match the AWS side (`SQS_MAX_RECEIVES` = the redrive policy's count, the model the worker's role allows) now come
from the same tfvars values as the resources, so they cannot drift.

</details>

**5.2** Why is the image built to GHCR, when the template has an ECR repository and an `ecr-push` role ready?

<details><summary>Answer</summary>

The Deployment's `image:` is in git, and an ECR address starts with the account id. A GHCR address
(`ghcr.io/szino/...`) does not. The workflow pushes with its own `GITHUB_TOKEN`, so the image needs no AWS role, and a
public image needs no pull secret in the cluster. The ECR alternatives either change the template's gitops module or
write the account id back into git.

</details>

**5.3** In the helpdesk project the app root was destroyed first (step 1b). Here it is step 2b, after Argo CD's
Applications are deleted. Why the difference?

<details><summary>Answer</summary>

There Terraform owned the app's namespace. Here Argo CD does: while its Applications exist, `selfHeal` would recreate
whatever is deleted under it, so they go first (step 2). The app root must still go before step 4, which deletes the
Gateway and with it the NLB: the app root's destroy reads the NLB (the VPC origin) and could not even plan without it.

</details>

**5.4** `apply-all.sh` now stops if `enable_gitops` is not `true`. Why is that a hard error here and not in the
helpdesk project?

<details><summary>Answer</summary>

The helpdesk project deployed its backend with a pipeline (GitHub Actions and CodeBuild); GitOps was optional. This
project has no push deploy at all: the Deployments, the ExternalSecrets and the Jobs come only from Argo CD. Without it
the AWS side would be built and nothing would ever run on it.

</details>

**5.5** Why does `github-ci-secrets.sh` copy only the frontend's values to GitHub, not a backend deploy role?

<details><summary>Answer</summary>

GitHub Actions deploys only the frontend (the build to S3, then a CloudFront invalidation). The backend is deployed by
Argo CD from inside the cluster; the CI's part there is to build the image and change git. There is no backend deploy
role to copy, and none to leak.

</details>

## 6. Phase E: the app's manifests

Notes: "Phase E: the app's manifests (what Argo CD deploys)"

**6.1** The migration is an Argo CD **Sync** hook in wave -1. Why not a **PreSync** hook, the usual choice for a
migration?

<details><summary>Answer</summary>

A PreSync hook runs before every resource of the sync. On the first sync the ExternalSecrets (wave -2) do not exist
yet, so the Secret `db` would not exist, and the migration pod would wait for it for ever. In the Sync phase the waves
are kept: the secrets first, then the migration, then the code that needs the new schema.

</details>

**6.2** In the helpdesk project the deploy build ran the migration, then `kubectl apply`. Who decides the order here,
and when does it run?

<details><summary>Answer</summary>

The manifests themselves (the sync-wave annotations), and Argo CD keeps that order on every sync: after every new image
tag in git, after a sync by hand, after a rebuilt cluster. No pipeline runs commands against the cluster. If the
migration fails, the sync stops before wave 0, so the new code never starts on an old schema.

</details>

**6.3** The api's Deployment has no `replicas` field. What would happen with `replicas: 2` in git?

<details><summary>Answer</summary>

The HPA sets the Deployment's replicas (2-6). Argo CD compares the live object with git: with `replicas: 2` in git, every
sync (and `selfHeal`) would set it back to 2, and the HPA would raise it again. The two would fight; under load the api
would keep losing pods. Without the field in git, Argo CD has nothing to compare, and the HPA owns the number.

</details>

**6.4** Why is `create-admin` a Job in `k8s/jobs/`, applied by hand, and not in `k8s/apps/` with the rest?

<details><summary>Answer</summary>

Everything in `k8s/apps/` is desired state that Argo CD applies again and again. The app refuses to create a user that
exists (it never resets a working admin's password), so a Job that Argo CD re-ran would fail on every sync after the
first, and the Application would show an error for ever. Creating the first admin is an operator's action, done once.

</details>

**6.5** Someone runs `kubectl -n feedback-insights scale deployment worker --replicas=3` to tag faster. What happens,
and what is the right way?

<details><summary>Answer</summary>

Argo CD sees the live object differ from git (`replicas: 1`) and, with `selfHeal`, sets it back to 1 within minutes.
In GitOps the change is a commit: `replicas: 3` in `worker-deployment.yaml`, a pull request, a merge. It costs more
Bedrock calls at once, not more in total: the same items get tagged, only faster.

</details>

**6.6** The api runs with `AI_PROVIDER=bedrock`, but it has no AWS role. Why both?

<details><summary>Answer</summary>

The api never calls the model; it only estimates what a reprocessing would cost, with the model's prices, so it must
know which model the worker uses (`BEDROCK_MODEL_ID` from the Secret `config`). Its ServiceAccount `api` has no Pod
Identity association: if the api ever tried to call Bedrock or SQS, AWS would refuse it. Only `worker` has the role.

</details>

**6.7** The worker has one replica and no PodDisruptionBudget. Why no PDB, when the api has one?

<details><summary>Answer</summary>

A PDB with `minAvailable: 1` on a single replica forbids every voluntary eviction: a node drain or a Karpenter
consolidation would wait for ever. The worker can go away safely: a message it had in hand comes back after the
visibility timeout, and the new worker tags it. The api has two or more pods, so its PDB lets one go at a time.

</details>

**6.8** The ExternalSecrets name `feedback-insights/db`, not an ARN, and refer to a `ClusterSecretStore`. What would
break if they used a namespaced `SecretStore` defined in this folder instead?

<details><summary>Answer</summary>

Nothing would break at once, but the store would need the AWS side in git: its region, and (without the controller's
own role) an auth block naming a ServiceAccount with a role. The `ClusterSecretStore` is Terraform's: it knows the
region and uses External Secrets' Pod Identity role, and only this namespace may use it. Git keeps only "which secret".

</details>

**6.9** How does the namespace get the `restricted` pod security level, when the folder may contain no `Namespace`
manifest?

<details><summary>Answer</summary>

The platform's ApplicationSet creates the namespace (`CreateNamespace=true`) with `managedNamespaceMetadata` labels:
`gateway-access: "true"` and now `pod-security.kubernetes.io/enforce: restricted`. So every project namespace gets it,
from the platform, and a project cannot lower it from git. A pod without `runAsNonRoot`, `seccompProfile`,
`allowPrivilegeEscalation: false` and dropped capabilities is refused at creation.

</details>

**6.10** Until phase F, both kustomizations say `newTag: not-built-yet`. What does the cluster show, and why is that
not a reason to put `latest` there?

<details><summary>Answer</summary>

The pods wait in `ImagePullBackOff` (and the migration Job with them): there is no image with that tag. `latest` would
pull something, but git would no longer say WHICH image runs: a new push would change the cluster without a commit, and
Argo CD could not tell the difference. A fixed tag (the commit SHA) makes every new image a commit Argo CD sees.

</details>

**6.11** The RDS CA bundle was not in the commit, yet the `helm-charts` check, which runs `kubectl kustomize` on the
folder, was green. How?

<details><summary>Answer</summary>

Two things together. `.gitignore` ignores `*.pem`, so `git add -A` skipped the file (it was only on the disk, where
the local check passed). In the CI, `kubectl kustomize ... | kubeconform` ran in GitHub's default shell, `bash -e`
without `pipefail`: the failing kustomize did not count, only kubeconform did, and it found nothing wrong in an empty
input. With `shell: bash` GitHub adds `-o pipefail`, and the step fails as it should.

</details>

## 7. Phase F: the deploy

Notes: "Phase F: the deploy"

**7.1** In the helpdesk project, what did the deploy pipeline need to reach the cluster, and what does this one need?

<details><summary>Answer</summary>

The helpdesk pipeline needed a way into the cluster: a CodeBuild project inside the VPC, a role with an EKS access
entry and a Kubernetes Role to run `kubectl`. This one needs no right on the cluster at all: it pushes an image to a
registry and gets a commit into git. Argo CD, inside the cluster, pulls the change. A stolen CI credential here can
open a pull request, not change the cluster.

</details>

**7.2** Why can't the workflow open the tag's pull request with its own `GITHUB_TOKEN`?

<details><summary>Answer</summary>

Events made with `GITHUB_TOKEN` start no new workflow run (GitHub's guard against endless loops). The pull request
would exist, but `app-ci` and `terraform-pr` would never run on it, so the 7 required checks would never report, and
the ruleset would keep it open for ever. A GitHub App's token is a different identity: its pull request starts the
checks like anyone's.

</details>

**7.3** Why does the bot go through a pull request and the same checks, instead of a ruleset bypass that lets it push
to `main`?

<details><summary>Answer</summary>

A token that can push to `main` without checks could deploy anything: it would be the most valuable credential of
the repository. Through a pull request the bot can only propose; the ruleset and the checks decide, exactly as for a
person. Auto-merge only waits for the checks, it cannot skip one.

</details>

**7.4** How do you roll back a bad backend deploy here, and how did it work in the helpdesk project?

<details><summary>Answer</summary>

Here: revert the bot's commit (`git revert`, a pull request, a merge). The kustomizations point at the previous tag
again, and Argo CD deploys it; git shows who rolled back and when. In the helpdesk project: run the pipeline again with
the old image, or `kubectl rollout undo` by hand, which the next deploy would silently overwrite.

</details>

**7.5** Why does the bump close older open deploy pull requests?

<details><summary>Answer</summary>

Two merges close together give two deploy pull requests that change the same `newTag` line. Once the newer is merged,
the older conflicts (and the ruleset wants every branch up to date). Its image is older anyway: only the newest SHA
should be deployed.

</details>

**7.6** The frontend's `assets/` files get a one-year cache, `index.html` none. Why does that work after a deploy?

<details><summary>Answer</summary>

Vite puts a hash of the content into every asset's name (`index-3f9a1c.js`): a new build means new names, so an old
cached file is never asked for again. `index.html` keeps its name and points at the new assets: it must always be
fetched fresh (`no-cache`), and CloudFront's copy is dropped with an invalidation. The assets are uploaded first, so a
new `index.html` never points at a file that is not there yet.

</details>

**7.7** The frontend deploy needs Szino's approval (the `production` environment), the backend's does not. Why the
difference?

<details><summary>Answer</summary>

The backend's change was already reviewed in its own pull request, and the bot's pull request only carries the tag,
checked by the ruleset. The frontend job holds an AWS role that can overwrite what every visitor's browser loads, and
it runs with that role directly: the environment's approval is the human check before the role is used.

</details>

**7.8** The GHCR package came out public without a click. Why, and how was it checked the way the cluster sees it?

<details><summary>Answer</summary>

The image carries the label `org.opencontainers.image.source=https://github.com/SziNo/feedback-insights-cloud-native`,
which links the package to the repository; a linked package takes the repository's visibility, and the repository is
public. Checked after `docker logout ghcr.io` with `docker manifest inspect`: without any credentials, like the nodes.

</details>

## 8. Phase G: metrics, the dashboard, the alerts

Notes: "Phase G: metrics, the dashboard, the alerts"

**8.1** The helpdesk project's dashboard was a Terraform resource. Why is this one a file in the app's folder, and what
had to change on the platform for it?

<details><summary>Answer</summary>

With GitOps the app's whole state, its monitoring included, is in git and deployed by Argo CD; a dashboard written by
Terraform would mean two tools deploying one app. But Argo CD may not write into `monitoring` (a platform namespace),
and Grafana's sidecar looked only there. So the platform's Grafana now looks for labelled ConfigMaps in every
namespace (`searchNamespace: ALL`).

</details>

**8.2** Why a PodMonitor and not a ServiceMonitor?

<details><summary>Answer</summary>

A ServiceMonitor finds its targets through a Service, and the worker has none: nothing calls it. A Service only for
the scrape would be one more object to keep in step. A PodMonitor selects the pods by label and the port by name.

</details>

**8.3** The dead-letter alert uses the worker's `worker_items_total{result="failed"}`, not the DLQ's message count.
Why, and what does it mean when it fires?

<details><summary>Answer</summary>

The DLQ's count is an SQS metric in CloudWatch; Prometheus would need an exporter with its own AWS role. The worker's
drain moves every dead-lettered message into a `failed` item and counts it, so the counter says the same, one step
later, and only for items that really failed. It means: the model failed 5 times on an item, nobody will tag it
automatically; fix the cause, then reprocess it from the admin page.

</details>

**8.4** The dashboard shows the Bedrock cost in USD. Where does the number come from, and why not trust it blindly?

<details><summary>Answer</summary>

`provider_tokens_total` (input and output, counted by the worker from every model call) times the app's own list
prices (0.078 and 0.312 USD per million tokens). It is an estimate: prices change, the app's prices are settings, and a
call that failed after using tokens may not be counted the same way. The bill (Cost Explorer) is the truth, a day
later; phase H compares the two.

</details>

**8.5** `WorkerNotReady` fires, but the worker pod is `Running`. What is the likely cause, and where do you look?

<details><summary>Answer</summary>

Running but not ready: the worker's `/readyz` turned 503 after three provider errors in a row without a retry, so the
model calls fail: its rights (the worker's role, the inference profile), the model, or the region. The worker's logs
(the dashboard's logs panel) show the error. A crash loop instead would point at the start check (`SQS_MAX_RECEIVES`
against the redrive policy) or the database.

</details>

## 9. Phase H: the live test

Notes: "Phase H: the live test"

**9.1** The first sync failed while RDS was still being built. Ten minutes later the secret existed, yet the
Application stayed `OutOfSync`. Why did Argo CD not try again?

<details><summary>Answer</summary>

An automated sync runs once per new commit. If it fails, Argo CD tries again only as the sync policy's `retry` says,
and the default (5 tries, a few minutes) was used up before RDS was ready. After that, nothing new happened in git, so
no new sync started: only a commit, a sync by hand, or a longer `retry` help. Healing (`selfHeal`) is no help either:
it corrects drift after a sync, it does not repeat a failed one.

**The trap:** phase D's notes predicted the opposite ("fails, then a later sync succeeds"); the live test showed it.

</details>

**9.2** Why is the fix a longer `retry`, and not `limit: -1` (retry for ever)?

<details><summary>Answer</summary>

Twenty minutes covers what a fresh lab waits for (RDS, about 10-15). A real error, a typo in a manifest, would retry
for ever without end, and the Application would show "retrying" instead of `Failed`: the error would be harder to see.

</details>

**9.3** The app had a test for the route label, and it was green, yet in the cluster every request was
`route="unmatched"`. What did the test not cover?

<details><summary>Answer</summary>

The test added its routes to the app directly (`@app.get`). The real app includes routers with a prefix
(`APIRouter(prefix="/api")`), and since FastAPI 0.16x an included router sits in the route list as one wrapper with no
`path`: the middleware's walk over the list never found a template. A test is only as good as its likeness to the
real wiring: the new one includes a router with a prefix, and it fails on the old code.

</details>

**9.4** The fix changes `apps/api`. What happens in the cluster when it is merged, without anyone running a command?

<details><summary>Answer</summary>

`deploy-api` builds the image (`ghcr.io/.../api:<sha>`), the deploy bot opens a pull request with the new tag, the 7
checks run, auto-merge merges it, Argo CD sees the commit: the `migrate` hook runs (nothing to do), then the api and the
worker roll over to the new image. The api's PDB and `maxUnavailable: 0` keep it answering; the worker's messages in
flight come back after the visibility timeout and are tagged by the new worker.

</details>

**9.5** The load test ran 24 001 requests while the HPA added four api pods, with 0 failed. What kept new pods from
getting requests too early?

<details><summary>Answer</summary>

The readiness probe (`/readyz`, the database answers): a pod gets traffic from Envoy only once it is ready. Starting,
it is in the Deployment but not in the Service's endpoints. The rolling rules (`maxUnavailable: 0`) and the PDB do the
same in the other direction: an old pod goes only when a new one is ready.

</details>

**9.6** At 6 pods the HPA still showed 110 % of its target. What does that tell you, and what would you change for
real traffic?

<details><summary>Answer</summary>

The ceiling (`maxReplicas: 6`) was reached and the api is CPU-bound for these pages: more load only raises the latency.
Raise `maxReplicas` (Karpenter then starts nodes), make the work cheaper (smaller pages, a cache), or both. A lab's
ceiling is on purpose: it caps the cost.

</details>

**9.7** `maxSkew: 1` on `kubernetes.io/hostname` with `DoNotSchedule`: does it mean "never two api pods on one node"?

<details><summary>Answer</summary>

No: two nodes may differ by at most one pod. 2 pods land on 2 nodes, 6 pods 3 + 3 on two nodes. It spreads, it does
not isolate. A spot interruption then takes about half of the pods, never all.

**The trap:** the manifest's own comment said "never two pods on one node" until the live test showed 3 + 3.

</details>

**9.8** A node was terminated without a drain, and 150 of 150 requests from outside still got their answer. Name the
three things that made that possible.

<details><summary>Answer</summary>

The spread (the other node had pods to answer), readiness and Envoy (the dead pods left the endpoints at once), and
Karpenter (the missing capacity came back in 26-32 s). The worker's part: its messages in flight came back after the
visibility timeout, so nothing was lost either.

</details>

**9.9** A hand edit of the Secret `config` was undone at once. By what, and why is that the same idea as Argo CD's
`selfHeal`?

<details><summary>Answer</summary>

External Secrets: it watches the Secrets it owns and writes the value from Secrets Manager back. The source of truth is
outside the cluster (Secrets Manager for secrets, git for manifests); the cluster is a mirror, and a hand change is
drift to be corrected. A real change goes to the source: Terraform's tfvars, then an apply.

</details>

**9.10** The worker's role got an explicit deny on `bedrock:InvokeModel`. What did the worker do, step by step, and
why is `retryable: false` the right call for that error?

<details><summary>Answer</summary>

Every call failed with `AccessDeniedException`; the app did not retry inside the call (`retryable: false`), it gave the
message back to the queue; after three such errors in a row the worker reported itself not ready (`/readyz` 503).
Retrying a missing right a few seconds later changes nothing, it only burns time and calls; throttling would be
retried. The queue still tries the message again later (up to 5 receives), in case the right comes back.

</details>

**9.11** The live test cost 1.59 USD, and 57 % of it was "EC2 - Other". What is in that line, and what would you change
if the lab ran for a week?

<details><summary>Answer</summary>

Mostly the NAT gateway: its hours, and the gigabytes of images every node pulls through it; also the EBS volumes and
public IPv4 addresses. For a week: VPC endpoints for ECR and S3 (image layers stay inside AWS), fewer image pulls
(fewer, longer-lived nodes), or a NAT instance instead of the managed gateway. For three hours none of that pays off.

</details>

## 10. Phase I: the wrap-up, helpdesk vs Feedback Insights

Notes: "Phase I: the wrap-up"

**10.1** A teammate asks: "what did GitOps actually change for us, compared with the helpdesk's pipeline?" Give the
three biggest differences.

<details><summary>Answer</summary>

Nothing outside the cluster can change it (the CI has no right on it; a stolen CI credential can only open a pull
request). Git is the whole truth: a rollback is a `git revert`, and a hand edit in the cluster is undone at once. And the
order of a deploy (secrets, migration, code) is written in the manifests and kept by Argo CD on every sync, not by a
script someone runs.

</details>

**10.2** And what did GitOps cost?

<details><summary>Answer</summary>

Everything in git is public here, so every account-specific value needed another way in (Secrets Manager under fixed
names, GHCR for the image). The new tag needs a bot that can open a pull request that runs the checks (a GitHub App).
The first sync of a fresh lab waits for Terraform's resources, so it needs a long `retry`. And a change reaches the
cluster up to three minutes later (polling, no webhook into a closed cluster).

</details>

**10.3** What did calling a paid AI model add to the platform's side, beyond the app's code?

<details><summary>Answer</summary>

Rights without a key (Pod Identity, only the worker, only one model through one inference profile); a queue with a
dead-letter queue, so a slow or failing model never holds a web request and a failing item ends up visible; the
worker's readiness turning red when the model keeps failing; a cost panel and alerts on the model's retries and the
dead-letter queue; and PII masking before any text leaves.

</details>

## 11. Brought up to the template

**11.1** The template has new commits. Why does `git merge upstream/main` refuse in this repository, while it works in
Dishpatch?

<details><summary>Answer</summary>

This repository was made with "Use this template": GitHub copied the files into a new first commit, without the
template's history, so the two repositories have no commit in common and git has nothing to compare both sides with.
Dishpatch is a clone of its template with the whole history. Here the new changes come as a patch: the difference
between the template's last taken commit and its `main`, applied with `git apply -3`.

</details>

**11.2** All checks are green after the update. What does that prove, and what does it not?

<details><summary>Answer</summary>

That the code is valid: the formatting, `terraform validate`, the charts rendered with our values, the scripts linted,
the app's tests. Not that it builds: the order of the charts, the waits, IAM rights, the Gateway from inside the VPC
and the teardown only show on a real account. That is why the README says "not yet tested live", and names the
commit that was tested.

</details>
