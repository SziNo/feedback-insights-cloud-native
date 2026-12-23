# Documentation: feedback-insights-cloud-native

The documents of THIS project. The platform underneath (the cluster, Karpenter, the Gateway, observability, the CI,
the scripts) is explained in the template, in one place, so that it is kept up to date only there. The application
itself was built in its own repository, [feedback-insights](https://github.com/SziNo/feedback-insights), and is
documented there.

## This project

| Document                                     | What it answers                                                                                                                |
| -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| [../README.md](../README.md)                 | **what** the project is, and **how to run it on AWS**, step by step, with the checks                                           |
| [project-notes.md](project-notes.md)         | **every step** of the project in order: the decisions with their alternatives, how each part works, the code with its comments |
| [app-history.md](app-history.md)             | **where the app came from**: built by Claude Code in its own repository, copied here; the two fixes made here                  |
| [project-questions.md](project-questions.md) | the **check questions** of every phase, with their answers ("The trap" where the first guess was wrong)                        |

**Reading order:** the README for the big picture, then the notes phase by phase. After a phase, its questions in
`project-questions.md`: try to answer before opening an answer.

## The application (its own repository)

[feedback-insights](https://github.com/SziNo/feedback-insights): the app's code, its notes (every decision of the
application), its check questions, and the record of the experiment (the app was built by Claude Code from a brief).
Its notes end with a "Before the platform" list: the input of this project.

## The platform (in the template)

[eks-platform-template](https://github.com/SziNo/eks-platform-template), its `docs/` folder:

| Document                                                                                                             | What it answers                                                                 |
| -------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| [docs/README.md](https://github.com/SziNo/eks-platform-template/blob/main/docs/README.md)                            | the learning path: what to read, in which order                                 |
| [docs/guides/](https://github.com/SziNo/eks-platform-template/blob/main/docs/guides/README.md)                       | **how** the pieces fit together: the code, explained, and how to check it       |
| [docs/notes.md](https://github.com/SziNo/eks-platform-template/blob/main/docs/notes.md)                              | **why** the platform is built this way: every decision with its alternatives    |
| [docs/eks-jogosultsagok.md](https://github.com/SziNo/eks-platform-template/blob/main/docs/eks-jogosultsagok.md)      | EKS permissions in depth: IAM, RBAC and the bridges between them (in Hungarian) |
| [check questions](https://github.com/SziNo/eks-platform-template/blob/main/docs/guides/questions/check-questions.md) | the platform's check questions with their answers                               |

**"md 9.3" and the like** in the code's comments (`terraform/`, `.github/workflows/`) are chapters of
`eks-jogosultsagok.md`: that code came from the template unchanged, so its references point there.
