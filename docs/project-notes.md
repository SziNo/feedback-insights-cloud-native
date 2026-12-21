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
