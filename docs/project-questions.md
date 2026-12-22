# Check questions: feedback-insights-cloud-native

The check questions of every phase, with their answers. Try to answer before opening one. Where the first answer was
wrong, a line "**The trap**" says what it missed. The notes of each phase are in
[project-notes.md](project-notes.md).

## Contents

1. [Phase 0: the repository](#1-phase-0-the-repository)
2. [Phase A: the app in apps/](#2-phase-a-the-app-in-apps)
3. [Phase B: GitHub settings, the tfvars, the cost](#3-phase-b-github-settings-the-tfvars-the-cost)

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
