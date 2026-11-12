# Reck'N release runbook

Verified against the repositories on 2026-11-12 (local checkout, `origin/*` refs as last fetched).
Re-verify the workflow files at Gate 1 every run: they are the truth, this page is a summary.

## What actually deploys what

| Repo | Mechanism (cited) | Trigger | Target |
|---|---|---|---|
| `reckn-backend` | `.github/workflows/deployment.yml` | PR **merged** into `staging` or `main` (`pull_request: closed` + `merged == true`), or `workflow_dispatch` (inputs `environment`, `run_migrations`) | self-hosted runner labelled `staging` / `production`; secrets from Infisical; `pip install --no-deps -r requirements.txt`; `manage.py check`; `manage.py migrate --noinput` (always on merges); `pm2 startOrReload ecosystem.config.js --update-env`; health `http://localhost:8000/health/alb` and PM2 apps `reckn-backend`, `reckn-worker`, `reckn-beat` online |
| `dashboard` | `.github/workflows/deploy.yml` | PR merged into `staging` or `main`, or `workflow_dispatch` | static CRA bundle, pnpm build, S3 + CloudFront invalidation (staging bucket `reckn-web-test`); `concurrency` queues deploys, never cancels |
| `customer-expo` | EAS (`eas.json`: build `base, development, preview, staging, production`; submit `staging, production`; `appVersionSource: remote`) | manual | TestFlight / stores via `eas-release` |
| `reckn-host-app` | EAS (`eas.json`: build `development, preview, staging, production`; submit `production, staging`; `appVersionSource: remote`) | manual | TestFlight / stores via `eas-release` |
| `customer-web` | no workflow found, no `staging`/`dev` branch | unknown | **not covered by this skill — verify on first run** |

Other workflow files (`claude-*.yml` in reckn-backend and reckn-host-app) are review bots, not
deploys. `dashboard/deployment.yaml` at the repo root is a Kubernetes manifest (namespace
`stage`) that the current workflow does not use; treat it as legacy (verify before deleting
anything, and never delete from this skill).

Environments (llm-wiki `wiki/clients/reck-n/repos.md`):

| Service | Staging | Production |
|---|---|---|
| Backend API | `https://reckn-test.reckn.us` | `https://app.reckn.us/api/` |
| Dashboard | `https://testing.reckn.us` | `https://admin.reckn.us` |

Public health path: the workflow checks `/health/alb` on the runner's localhost. Whether it is
reachable through the public host (`https://app.reckn.us/health/alb`) is **unverified**; try it
read-only at Gate 4 and record the answer in `state/reckn/facts.md`.

## §1 Gate 1 — preflight (read-only)

For `reckn-backend` and `dashboard` (`R=<path>`):

```bash
git -C $R fetch --quiet origin dev staging main
git -C $R log --oneline --no-merges origin/staging..origin/dev           # what would ship
git -C $R log --oneline origin/main..origin/staging                      # staging not yet in prod
gh -R appxcale-reckn-org/<repo> pr list --base dev --state merged --limit 30 \
   --json number,title,mergedAt,headRefName
gh -R appxcale-reckn-org/<repo> pr list --base dev --state open --json number,title,headRefName
gh -R appxcale-reckn-org/<repo> run list --branch dev --limit 5 \
   --json workflowName,conclusion,headSha,url
git -C $R diff --name-only origin/staging..origin/dev -- '*/migrations/*'   # backend
git -C $R diff origin/staging..origin/dev | rg -o "(os\.environ\.get|os\.getenv|env\()\(?['\"][A-Z0-9_]+|REACT_APP_[A-Z0-9_]+" | sort -u
git -C $R log --format=%s origin/staging..origin/dev | rg -o "RECKN-[0-9]+" | sort -u
```

(`rg` falls back to `grep -oE` when not installed.) New env var names must exist in Infisical
for that environment: ask Camilo to confirm by name; never read values.

Blockers: CI red on the head SHA, a migration without a reviewed PR, an env var not confirmed,
`dev` behind `staging` (someone hotfixed staging: merge back first), an open PR the client
expects in this release.

## §2 Gate 2 — staging promotion

One PR per repo, `dev → staging`, titled `release: promote dev to staging (<date>)`, body listing
the cards. After OK:

```bash
gh -R appxcale-reckn-org/<repo> pr create --base staging --head dev --title "..." --body "..."
gh -R appxcale-reckn-org/<repo> pr merge <n> --merge      # merge commit, keeps history (verify repo setting)
gh -R appxcale-reckn-org/<repo> run list --branch staging --limit 1 --json databaseId,url
gh -R appxcale-reckn-org/<repo> run watch <id> --exit-status
```

Backend first, then dashboard. Smoke: `curl -s -o /dev/null -w "%{http_code}" <staging url>` for
both hosts, and a manual check of the changed screens by Camilo.

## §3 Gate 4 — production

Exact plan shown before asking `YES`: per repo the `staging → main` PR, head SHA, migrations list,
and for mobile the app, profile and version. After `YES`, same commands as §2 with
`--base main --head staging`, backend first. Mobile production builds go through the
`eas-release` skill (`--profile production --submit`); App Store release stays manual.

## §4 Health

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://app.reckn.us/api/
curl -s -o /dev/null -w "%{http_code}\n" https://admin.reckn.us
```

The workflow's own health step (PM2 apps online) is the authoritative check; quote its log
lines from `gh run view <id> --log | rg "healthy|online|not online"`.

## Rollback (propose only)

Backend: `workflow_dispatch` cannot pick a SHA; it checks out `main`/`staging`. A rollback is a
revert PR into the target branch (which redeploys on merge). Migrations are not reversed
automatically; a destructive migration needs a written plan before production.
Dashboard: revert PR into the branch, the workflow rebuilds.

## Known stale documentation (propose wiki fixes)

- `llm-wiki/wiki/clients/reck-n/backend.md` (Deploys section) says GitHub Actions SSHes into EC2,
  `git pull` + `pm2 restart`, and `developer → staging`. The live workflow uses self-hosted
  runners, Infisical, `pm2 startOrReload`, and triggers on merges into `staging` / `main`.
