# Feedback Insights frontend

A static React app. It calls the backend only under relative `/api/...` paths, so the same build works behind Vite's
dev proxy and behind CloudFront on AWS (set up in the platform repository): one origin, the session cookie and no CORS.

| Part          | Choice                                                                                  |
| ------------- | --------------------------------------------------------------------------------------- |
| UI            | React 19, TypeScript (strict), Vite                                                     |
| data          | TanStack Query (server state), the URL (the list's filters), no global store            |
| routing       | React Router 8, library mode (`createBrowserRouter`)                                    |
| style         | Tailwind CSS v4 (the Vite plugin), design tokens in `src/index.css`, small UI parts     |
| API types     | generated from the backend's OpenAPI document (`openapi-typescript`)                    |
| tests         | Vitest, Testing Library, jsdom; the network is mocked by MSW, so the real client runs   |
| lint / format | ESLint (typescript-eslint strict, react-hooks, jsx-a11y-x), Prettier with Tailwind sort |

## Pages

| Path             | Who    | What                                                                                      |
| ---------------- | ------ | ----------------------------------------------------------------------------------------- |
| `/login`         | anyone | the login; after it, back to the page the user wanted                                     |
| `/password`      | all    | changing one's own password; required (and the only page) while it is a temporary one     |
| `/`              | all    | the dashboard: key numbers, sentiment over time, topics, urgent items, the latest digest  |
| `/feedback`      | all    | the list: filters, free-text search, order, pages, the CSV export; all of it in the URL   |
| `/feedback/:id`  | all    | one item: the text, the AI's tags with their source and confidence, the history, the form |
| `/mismatch`      | all    | the list with one filter fixed: the stars and the AI's sentiment disagree                 |
| `/digests`       | all    | the weekly digests                                                                        |
| `/digests/:week` | all    | one week's text and numbers (any day of the week works in the address)                    |
| `/imports`       | admins | a CSV file: checked first (dry run), then imported; the earlier imports with their errors |
| `/reprocess`     | admins | put tagged items back in the queue: count and cost first, then a confirmation             |
| `/users`         | admins | new users with a temporary password, roles, disabling, password resets                    |

The dashboard's numbers come from `GET /api/stats`, which takes the list's filters: every number links to the list
showing exactly those items. The dashboard is loaded on its first visit, so the chart library (Recharts) is a separate
chunk and the other pages load without it.

## Structure

```text
src/
  api/        client.ts (fetch, CSRF, errors), types.ts, vocabulary.ts, schema.ts (generated)
  app/        the routes, the query client
  auth/       the session (the ["me"] query), the login, the password page, the route guards
  dashboard/  the dashboard, its two charts, their colours (chart.ts)
  digests/    the digest list and one week
  admin/      import, reprocessing, users
  feedback/   the list (also the mismatch view), its filters (filters.ts: URL <-> filters <-> API query), the detail
  layout/     the header and navigation
  ui/         Button, Field, Select, Checkbox, Fieldset, Badge, RoleBadge, Card, Alert, ConfirmDialog, PageHeader, Loading
  test/       the MSW server, fixtures, renderApp(), the request limit, the keyboard-only test
```

Pages use the `ui/` parts instead of repeating class lists. They are native elements (`button`, `select`, `input`,
`label`, `fieldset`, `details`, `dialog`) with a visible focus ring, so the whole app works with the keyboard. Every
chart has a table view with the same numbers, as links.

## Run it

The backend must run on port 8080 (`docker compose up` in the repository root, see the main README):

```bash
npm ci
npm run dev        # http://localhost:5173; /api is proxied to http://127.0.0.1:8080
```

## Check it

```bash
npm run lint       # ESLint and Prettier
npm run typecheck  # tsc
npm test           # Vitest; a test that sends more than 100 requests fails (a request loop)
npm run build      # tsc, then the production build in dist/
```

## The API types

`src/api/schema.ts` is generated; never edit it by hand. When the backend's routes or models change:

```bash
(cd ../api && uv run python -m feedback_insights.openapi_doc)   # rewrites apps/api/openapi.json
npm run gen:api                                                # rewrites src/api/schema.ts
```

A backend test fails when `openapi.json` is stale; the frontend CI job generates the types again and fails when they
differ from the committed file. `src/api/vocabulary.ts` holds the enum values as lists (the URL's filters are checked
against them); a type check fails the build when the backend adds a value the lists do not have.
