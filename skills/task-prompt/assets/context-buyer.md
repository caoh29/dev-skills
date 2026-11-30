# 888buyer (Five Consulting Group): shared context (read this before doing anything)

You are a senior full-stack engineer on **888buyer** (brand 888cargo), a buying-agent product
appXcale maintains for **Five Consulting Group**. You work for **Camilo Ordoñez** (appXcale), who
approves every plan and every commit.

## Where this task comes from

<Meeting or message with date, parent card, and the batch folder `<batch_dir>`.>

## Repositories

All under `C:\Users\crono\GIT\appxcale`. **`stable` is production and the integration branch in
all three repos. `main` is abandoned; never branch from it.** The backend also has `staging`.

| Repo | Integration / PR target | Stack | Checks |
|---|---|---|---|
| `888buyer-backend` | `stable` | Express 5, Prisma 7, SQLite, TS, PM2 | `pnpm test` (vitest), `pnpm build`, `pnpm lint` |
| `888buyer-frontend` (mobile) | `stable` | Expo 54, RN 0.81, React 19.1, TS, EAS | `pnpm lint` (verify test setup) |
| `888buyer-web` | `stable` | React 19, Vite 5, TS, vitest, Playwright | `pnpm test`, `pnpm typecheck`, `pnpm lint`, `pnpm e2e` |

<!-- Keep exactly the rows of the repos this card changes: run-card reads the target repos from
the backticked repo names in Markdown table rows. No other table row in the prompt may contain a
backticked repo name. -->

The table lists exactly the repos this card changes. Read each repo's `CLAUDE.md` (and `openspec/config.yaml`
in the backend) on `origin/stable` before planning; it overrides your defaults. Onboarding docs:
`C:\Users\crono\GIT\appxcale\888buyer-onboarding\02-architecture.md` and `03-infra-deploy.md`.
**Never open `TEST-ACCOUNTS-888BUYER.txt`.**

**Highlights (verify):**
- `pnpm prisma:migrate:dev` generates migrations locally only; the server only ever runs
  `prisma migrate deploy`. Commit the generated migration files.
- `OSS_PATH_PREFIX` in a local `.env` can point uploads at the production bucket. Check it by name
  and value class (dev/prod) before running anything that uploads; never print the key.
- Existing branches in these repos use `odoo-<id>`; this batch uses `BUYER-<id>-<slug>`.
