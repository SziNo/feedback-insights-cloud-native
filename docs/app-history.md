# App history: where the application came from

The application in `apps/` was not written in this repository. It was built first in its own repository,
[feedback-insights](https://github.com/SziNo/feedback-insights), and copied here in phase A, with one
fix (below).

## An experiment: the app was built by Claude Code

The first project on this platform, [helpdesk-cloud-native](https://github.com/SziNo/helpdesk-cloud-native), used an
app I had written myself and rewrote for the platform. For the second project I asked a different question: **can
Claude Code build a meaningful, production-grade application from a brief, on its own**, so that it then runs on my
platform?

- **The brief** (what to build, the rules, the platform contract, the lessons of the helpdesk):
  [docs/project-brief.md](https://github.com/SziNo/feedback-insights/blob/main/docs/project-brief.md) in the app's
  repository.
- **How it worked:** Claude Code planned every phase in plan mode; I reviewed each plan, often with corrections, and
  merged every pull request myself. A branch ruleset made "never push to `main`" a technical rule, not only a sentence.
- **The record of the experiment:**
  [docs/claude-code-log.md](https://github.com/SziNo/feedback-insights/blob/main/docs/claude-code-log.md): per phase,
  what it did on its own, where it was unsure, what I corrected, what went wrong; and at the end, "The experiment,
  summed up".
- **The split:** the app's repository is only the application. Everything DevOps (the cloud, IAM, secrets, the
  deploy, the CDN, the security headers, Dependabot) is built here, by hand, the same way as the helpdesk.

## What the app is

Feedback Insights: a fictional European electronics shop's existing customer feedback (generated sample data, about
4,000 items) is tagged by an AI model (sentiment, topics from a fixed list, urgency, a one-line summary). The tags are
plain database columns, so the team can filter, search, follow trends and find the urgent cases. Not a chatbot.

| Part     | Choice                                                                                                      |
| -------- | ----------------------------------------------------------------------------------------------------------- |
| backend  | Python 3.14, FastAPI, SQLAlchemy 2, Alembic; one image, four commands: `api`, `worker`, `migrate`, `digest` |
| database | MySQL 9.7 (RDS here)                                                                                        |
| queue    | Amazon SQS with a dead-letter queue (ElasticMQ locally); the worker's dispatcher is the outbox              |
| AI       | Amazon Bedrock, Amazon Nova Lite (`eu.` inference profile); a free `fake` provider for local runs           |
| frontend | React, TypeScript, Vite, Tailwind CSS, TanStack Query, Recharts                                             |

## What changed on the way here

The copy was made with `git archive` from the app repository's `main` (only tracked files), so `apps/` here started
byte for byte as that commit. One thing broke on the way: the image smoke test (`apps/api/scripts/smoke-test.sh`)
read the ElasticMQ queue config from the app repository's root folder `compose/`, which is not copied here (local
development stays in the app repository). The first `app-image` run failed at once with
`cd: scripts/../../../compose: No such file or directory`. The config now lives next to the script
(`apps/api/scripts/elasticmq.conf`, the queues unchanged), and the script reads it from there. The app's CI was copied as `.github/workflows/app-ci.yml` with its jobs
renamed `app-*`; its own lint job was left out, because the platform's `workflow-lint` already runs actionlint and
zizmor. Changes to the app from now on are made here.

**In the live test (phase H):** the HTTP metrics labelled every request `route="unmatched"`. The middleware looked
the route up in the app's route list, and FastAPI 0.16x keeps an included router's routes behind one wrapper, so no
real route matched. It now takes the route the router matched (`scope["route"]`) plus its router's prefix. A test
with an included router covers it; the old test only had routes added to the app directly.
