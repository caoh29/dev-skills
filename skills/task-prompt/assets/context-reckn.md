# Reck'N: shared context (read this before doing anything)

You are a senior full-stack engineer on **Reck'N**, a venue ordering, events and payments
platform that appXcale builds for its client **Alex**. You work for **Camilo Ordoñez**
(appXcale), who approves every plan and every commit.

## Where this task comes from

<One paragraph: the meeting, audit or client message the cards came from, with the parent Odoo
id. Say where the whole batch lives: `<batch_dir>`, ordered least to most complex.>

**Read first:** <docs, specs or tests that pin today's behaviour, with repo@branch paths>.

The evidence lines in this prompt were re-checked on `origin/<integration>` on <DATE>
(<repo> <sha>, …). **Re-check them before you rely on them**, because they move.

## Repositories

All under `C:\Users\crono\GIT\appxcale`. Ignore copies with a numeric suffix (for example
`customer-expo-3348`) and `cw-link`; those are other people's worktrees or second clones.
The table lists exactly the repos this card changes.

<!-- Keep exactly the rows of the repos this card changes: run-card reads the target repos from
the backticked repo names in Markdown table rows. No other table row in the prompt may contain a
backticked repo name; cite code as `repo@branch:path:line` outside tables. -->

| Repo | Integration / PR target | Stack | Checks |
|---|---|---|---|
| `reckn-backend` | `dev` | Django 3.2, DRF, Celery/RabbitMQ, Redis, Postgres, Python 3.10 | `python C:/Users/crono/GIT/dev-skills/_workflow/test_reckn.py <labels>` (checks Redis, locks DB, runs `TransactionTestCase` last) |
| `dashboard` | `dev` | React 17, CRA, React Router 5, axios, react-bootstrap | `CI=true npx react-scripts test --watchAll=false <path>` (no `--` before the path: it drops the filter); build with `CI=false npx react-app-rewired build` (`npm run build` is a silent no-op on Windows) |
| `reckn-host-app` | `dev` | Expo 55, React 19.2, TS | `npm run lint`, `npm test` |
| `customer-expo` | `dev` | Expo 55, RN 0.83, expo-router, NativeWind, Zustand, React Query | `npm run lint`, `npm test` (only `*.test.ts` run; no React Native Testing Library) |
| `customer-web` | `main` | React 19, Vite 6, TS | `npm run lint`, `npm run build` |

dashboard, reckn-host-app and customer-expo carry `pnpm-lock.yaml`; customer-web carries
`package-lock.json`. Use the repo's own package manager for installs. Before planning, read each
repo's own guidance on its integration branch; it overrides your defaults:
- `CLAUDE.md`: reckn-backend, customer-expo.
- `openspec/config.yaml`: reckn-backend, dashboard, customer-expo.
- `.agents/skills/enforce-project-structure`: customer-expo, reckn-host-app.

**reckn-backend highlights (verify on `origin/dev`):** new endpoints in `API_v2/` as ViewSets
with explicit permissions, `API_v1` frozen; money is `DecimalField`; every `logger.error` is a
billable Sentry event; auth is DRF authtoken (its `CLAUDE.md` still says SimpleJWT; it is
wrong). Tests use a remote DB: never run two test
processes against the same DB, and compare failures against clean `dev` before blaming your
change. Your local runserver writes to the **shared staging RDS**.

**App highlights:** host-app payloads are snake_case, customer-expo's camelCase; customer-expo
keeps route files thin and puts API paths in `src/lib/axios/axios.config.ts`.
