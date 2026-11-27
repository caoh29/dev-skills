---
name: deploy-reckn
description: "Trigger: deploy reckn, release reckn, promote to staging, promote to production. Gated Reck'N release: backend and dashboard via GitHub Actions promotion PRs, mobile via eas-release."
license: Apache-2.0
metadata:
  author: "caoh29"
  version: "1.0"
---

# deploy-reckn

## Activation Contract

Load when Camilo wants to inspect, promote or release Reck'N to staging or production:
`reckn-backend` and `dashboard` (promotion merges `dev → staging → main` trigger GitHub Actions),
and the mobile apps `customer-expo` / `reckn-host-app` (EAS). Repo paths and branches come from
`DEV_SKILLS/_workflow/projects.yaml` (`DEV_SKILLS` = env, else two levels above this file's real
path, else `C:/Users/crono/GIT/dev-skills`).

## Hard Rules

1. Gate 1 (preflight) is read-only. Nothing is created, merged, built or submitted before the gate
   that owns it is approved in the current turn.
2. Production needs the literal answer `YES` to an exact plan (PRs, SHAs, migrations, apps,
   versions). Anything else is a no.
3. Never print secrets. Env vars are checked by name only; Infisical values are never read.
4. Workflow files are the truth. If live state (workflow triggers, branches, URLs) contradicts
   `references/runbook.md` or the wiki, STOP and propose the fix per
   `_workflow/knowledge-routing.md` before continuing.
5. Odoo is written only at Gate 5, after approval, with read-back
   (`_workflow/odoo-writes.md`). Never edit descriptions, never delete.

## Decision Gates

| Gate | Needs | Then |
|---|---|---|
| 1 Preflight | nothing (read-only) | report, ask to promote to staging |
| 2 Staging | OK on the PR list | open/merge `dev → staging` PRs, `gh run watch`, smoke staging |
| 3 Mobile staging (if app changes) | OK on profile + version | `eas-release` skill preflight, then build/submit |
| 4 Production | literal `YES` | `staging → main` PRs, watch runs, health check; mobile production via `eas-release` |
| 5 Close-out | OK on notes + moves | chatter notes and card moves, read back |
| Workflow run fails | — | STOP, show the failing step log, propose a fix; never re-run blindly |

## Execution Steps

1. Run Gate 1 preflight deterministically via
   `python C:/Users/crono/GIT/dev-skills/_workflow/release_check.py --target staging|prod`
   (gathers commits ahead, `RECKN-<id>` cards, new Django migrations, new env var names,
   mobile native/config triggers, and open PRs targeting `dev`), then cross-check CI on head SHA
   per `references/runbook.md` §1.
2. Present the preflight table and the exact staging plan. STOP.
3. Gate 2 per runbook §2; smoke the staging URLs. Report run URLs and results.
4. Gate 3 only if `customer-expo` or `reckn-host-app` changed: hand off to the `eas-release`
   skill with the repo and profile (`staging`).
5. Gate 4 per runbook §3 after `YES`; then health checks §4.
6. Gate 5: propose one English chatter note per card plus stage moves; STOP; write and read back.
7. Save the release summary to `state/reckn/facts.md` (dated) and mirror per
   `_workflow/sync_state.md`.

## Output Contract

- Gate 1: table (repo, commits ahead, PRs, CI, migrations, env vars, cards) + blockers.
- Each later gate: what ran, run URL, conclusion, health/smoke status codes.
- Close-out: per card the note posted and the stage read back; stale facts with proposed fixes.

## References

- `references/runbook.md` — commands per gate, workflow citations, URLs, unverified items.
- `../../_workflow/odoo-writes.md`, `../../_workflow/knowledge-routing.md`.
- Skill `eas-release` (mobile build/submit), if available.
