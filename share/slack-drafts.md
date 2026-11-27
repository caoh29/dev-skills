# Slack drafts: read-only production debugging skills

Drafts only. Nothing here has been sent.

## 888buyer

> Hi team, the read-only production debugging skill for 888buyer is on `stable`: https://github.com/DevSoft88Cargo/888buyer-backend/commit/6bcc751
>
> It lives in `.claude/skills/debug-888buyer/`. Any agent session can now investigate a prod issue (pm2 and nginx logs, cron runs, the database) without being able to change anything:
> - It logs in as a dedicated Linux user, `debug`: no sudo, password locked, and a `restrict` SSH key, so no tunnels.
> - The pm2 and cron logs are read-only bind mounts, so the kernel refuses writes.
> - The database is a redacted SQLite copy, rebuilt every 10 minutes, with passwords, refresh tokens, OTP codes and push tokens blanked. The live DB and `.env` are out of reach.
>
> To get access, generate a key (`ssh-keygen -t ed25519 -f ~/.ssh/888buyer-debug`) and send me the `.pub`.

## Mi Nómina

> Hi team, Mi Nómina now has a read-only production debugging skill: https://github.com/appXcale/mi-nomina/commit/5254c66 (PR https://github.com/appXcale/mi-nomina/pull/43)
>
> It lives in `.claude/skills/debug-mi-nomina/` and follows the 888buyer pattern:
> - A `debug` Linux user (no sudo, locked password, `restrict` key) reads the Django, PM2 and nginx logs through read-only bind mounts.
> - Postgres access is a `debug` role with peer auth, read-only by default, no rights on the app tables, and `SELECT` only on masked views. Names, document numbers, contact and bank data are hidden, and salaries and amounts are rounded to the nearest million.
> - A hook blocks any write command (SQL writes, pm2 restarts, file changes, git, `manage.py migrate`) before it runs.
> - The repo also gets a root `.gitignore` for local credentials.
>
> One step is still pending: the setup script (`server/setup-debug-user.sh`) has not been run on the production droplet yet. Until then the skill can't connect. I'll do a dry run first, then apply and verify.
