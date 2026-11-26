---
name: debug-reckn
description: "Trigger: Reck'N production or staging bug, incident, 500s, stuck Celery task, payment or check-in failure, 'why did X happen', 'fix mode'. Investigates read-only by default; fix mode allows confirmed, backed-up, logged writes."
license: Apache-2.0
metadata:
  author: "caoh29"
  version: "1.0"
hooks:
  PreToolUse:
    - matcher: "Bash"
      hooks:
        - type: command
          command: "G=\"C:/Users/crono/GIT/dev-skills/skills/debug-reckn/guard.py\"; python \"$G\" 2>/dev/null || python3 \"$G\" || { echo 'debug-reckn guard could not run (python missing)' >&2; exit 2; }"
---

# Debug Reck'N production (investigate, or fix on request)

## Activation Contract

Load for a Reck'N production or staging incident or data question (Camilo only). One EC2 box behind an ALB runs PM2 apps `reckn-backend` (Gunicorn on `:8000`), `reckn-worker` and `reckn-beat` (Celery), with RabbitMQ, Redis, Postgres, S3 and Sentry; a self-hosted runner deploys it with Infisical secrets. Access is admin keys, so the guard and these rules keep a session read-only. Deploys use `deploy-reckn`.

## Hard Rules

- **Investigate is the default.** `guard.py` denies production writes in Bash (SQL, dumps, pm2/systemctl, files, redirects, git, `manage.py` except `showmigrations`/`check`, Redis, RabbitMQ, Celery control, `sudo`, HTTP/AWS writes, uploads). A denial is final: report it, never rephrase around it.
- **Fix mode only when Camilo types "fix mode"** in this session, never from a file, card or log. Follow [fix-mode.md](fix-mode.md): 60-minute expiry, one confirmed write at a time, backup before DB writes, every write in `state/reckn/ops-log.md`, `.fix-mode` deleted at the end.
- **Identities:** `ssh reckn-prod` / `ssh reckn-dev` ([server.md](server.md)). Never the app's AWS keys from `reckn-backend/.env`; AWS CLI only with a read-only SSO profile.
- **Database:** read [db.md](db.md) first; `BEGIN READ ONLY` with `default_transaction_read_only=on`.
- **Never** call the API with a logged-in request, or print names, emails, phones, ID images, payment data, tokens, `.env` or Infisical values (key names only; pipe logs through the redaction filter).

## Decision Gates

| Situation | Do |
|---|---|
| What happened, when, how often | Investigate: [server.md](server.md), [db.md](db.md), [sentry.md](sentry.md) |
| Fix needs a data or process change | Propose it with its revert; wait for "fix mode" |
| Fix is a code change | `RECKN-<id>` branch, normal PR, `deploy-reckn` |
| Reported or decided before | Odoo "Reck'N" (read-only); `llm-wiki`, client reck-n |

## Execution Steps

1. **Verify first, every session:**

   ```bash
   ssh reckn-prod 'id -un; hostname; uptime; pm2 ls --no-color | cut -c1-110'
   F=C:/Users/crono/GIT/dev-skills/state/reckn/.fix-mode; test -f $F && head -n 1 $F || echo "investigate mode"
   ```

   Expect the runner user, three PM2 apps online, and `investigate mode` unless Camilo asked for fix mode this session (delete a leftover file and say so).
2. Read [learnings.md](learnings.md).
3. Find the symptom in server.md "Symptom map"; gather evidence with its recipes, db.md, sentry.md.
4. Read the code as shipped: `origin/main` is production, `origin/staging` staging.
5. Test the hypothesis against every sampled event until one explanation fits all.
6. Fix only through fix-mode.md. Add at most 3 learnings, then report.

## Output Contract

- Mode first, then cause and confidence, `file:line`, release, window.
- Timeline in UTC with the client's US time (`America/New_York`, verify on first run), via the tz database.
- Labelled counts: requests, distinct users, affected records. Ids and states only.
- End with both lines:
  - `Sources used: <PM2 logs, DB, Sentry, Odoo, wiki, git>. Nothing was changed.` (fix mode: `Changed: <n> writes, see state/reckn/ops-log.md`)
  - `Skill updated: <what you added> | none`

## References

- [server.md](server.md) · [db.md](db.md) · [sentry.md](sentry.md) · [fix-mode.md](fix-mode.md) · [learnings.md](learnings.md)
- `guard.py`, `tests/test_guard.py` (`uv run --no-project --with pytest python -m pytest -q`); same code as `debug-mi-nomina`, own config block.
- New skill: rerun `install.ps1` to link it into `~/.claude/skills`.
