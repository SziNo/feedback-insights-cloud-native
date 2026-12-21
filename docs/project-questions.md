# Check questions: feedback-insights-cloud-native

The check questions of every phase, with their answers. Try to answer before opening one. Where the first answer was
wrong, a line "**The trap**" says what it missed. The notes of each phase are in
[project-notes.md](project-notes.md).

## Contents

1. [Phase 0: the repository](#1-phase-0-the-repository)
2. [Phase A: the app in apps/](#2-phase-a-the-app-in-apps)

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
