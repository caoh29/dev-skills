---
name: deploy-888buyer
description: "Trigger: deploy 888buyer, deploy five c, release 888buyer. Gated manual 888buyer release: SQLite backup, backend on the VM, web via deploy.sh, mobile via eas-release."
license: Apache-2.0
metadata:
  author: "caoh29"
  version: "1.0"
---

# deploy-888buyer

## Activation Contract

Load when Camilo wants to inspect or release 888buyer (Five Consulting Group): `888buyer-backend`
on the single VM, `888buyer-web` via its `deploy.sh`, and `888buyer-frontend` (Expo mobile) via
EAS. All three ship from `stable`. There is no CI/CD and no branch protection on `stable`.
Paths come from `DEV_SKILLS/_workflow/projects.yaml`.

## Hard Rules

1. Gate 1 is read-only (local git, `gh`, read-only SSH commands). Nothing mutates before its gate
   is approved in the current turn; production needs the literal `YES` to an exact plan.
2. Back up the production SQLite DB on the VM (`sqlite3 .backup` + `PRAGMA integrity_check` = `ok`)
   before any backend change. No backup, no deploy.
3. Never run `prisma migrate dev` on the VM; only `pnpm prisma:migrate:prod` (= `migrate deploy`).
4. Never build on the VM (2 GB RAM). Web builds run locally through `deploy.sh`.
5. Restart PM2 apps by name (`888buyer-backend`, `888buyer-backend-prod`), never by id.
6. Never print or copy secrets: host keys, IPs from docs stay referenced, not pasted into state
   files; server `.env` and `.env.<mode>` are checked by key name only. Never open
   `888buyer-onboarding/TEST-ACCOUNTS-888BUYER.txt`.
7. Anything marked "verify on first run" in the runbook is confirmed read-only and recorded in
   `state/buyer/facts.md` before it is relied on. Contradictions with the onboarding docs: STOP
   and propose a doc fix (`_workflow/knowledge-routing.md`).

## Decision Gates

| Gate | Needs | Then |
|---|---|---|
| 0 Access | SSH alias or `--host/--key` works read-only | else STOP: Workbench path, ask Camilo |
| 1 Preflight | nothing | report commits/PRs/migrations/env names/cards; ask |
| 2 Staging backend (optional) | OK | `dev` user, `staging` branch, same steps as prod |
| 3 Production | `YES` | backup → backend → web → health |
| 4 Mobile | OK on profile + version | `eas-release` skill; App Store release stays manual |
| 5 Close-out | OK | chatter notes + card moves, read back |
| PM2 crash-loop after restart | — | `pm2 stop <name>`, read err log, STOP and report |

## Execution Steps

1. Gate 0 and Gate 1 per `references/runbook.md` §0–§1.
2. Present the plan (order: backend → web → mobile) and STOP.
3. Gate 3 per runbook §2 (backup), §3 (backend), §4 (web), §5 (health).
4. Gate 4 per runbook §6 via `eas-release`.
5. Gate 5: propose notes and moves per `_workflow/odoo-writes.md`; STOP; write; read back.
6. Record the release and any confirmed "verify" facts in `state/buyer/facts.md`; mirror per
   `_workflow/sync_state.md`.

## Output Contract

- Gate 1 table: repo, commits on `stable` since last release, migrations, env names, cards,
  blockers (access, missing `.env.<mode>`).
- After Gate 3: backup path and integrity result, deployed SHA, `pm2 ls` status, web release id,
  health status codes.
- Close-out: notes posted and stages read back; verify-items confirmed or still open.

## References

- `references/runbook.md` — commands, sources, verify-on-first-run list, known doc conflicts.
- Onboarding: `C:/Users/crono/GIT/appxcale/888buyer-onboarding/03-infra-deploy.md`,
  `06-deploy-runbook.md`; repo `888buyer-web/DEPLOY.md`.
- Skill `eas-release`, if available.
