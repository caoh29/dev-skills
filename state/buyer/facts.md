---
project: buyer
kind: facts
updated_at: 2026-11-24T15:50:00-05:00
engram_sync: done
engram_topic: buyer/facts
---

# Facts — buyer

Dated, confirmed personal facts (see _workflow/knowledge-routing.md). Newest first.

## 2026-11-24 — backend release 0ce3940 to production (PR #23, Odoo 3573)

- **What shipped:** prod went from `bdead9f` to `0ce3940`, WhatsApp off (no `WHATSAPP_ENABLED=true` in `.env`). Migration `20261117120000_backfill_whatsapp_notification_preference` added 8 rows. Staging not deployed.
- **Backup:** `oss://888buyerbucket-prod-backups/daily/20261124T204708Z.sqlite.gz` (script checks integrity).
- **Health:** internal and public 200, PM2 online, bind `127.0.0.1:3001`. `package-lock.json` is dirty in the prod checkout since before the release.

## 2026-11-23 — backend release bdead9f to production (PR #24)

- **What shipped:** prod went from `9379255` to `bdead9f`. The API now binds `127.0.0.1:3001`, set by the `HOST` default, and no longer sends `X-Powered-By`. Staging was not deployed (barely used; its checkout is still on `feat/image-performance`, `*:3000`).
- **Backup:** `oss://888buyerbucket-prod-backups/daily/20261123T115632Z.sqlite.gz`, from `~/bin/prod-backup.sh`, which runs its own integrity check.
- **Restart:** `pm2 restart 888buyer-backend-prod` gave 3.6 s of non-200 on `127.0.0.1:3001`. Afterwards: status online, 1 restart, 0 unstable. The external health check is 200 and direct `:3001` times out.
- **Verify-items confirmed:**
  - Root SSH works with the Alibaba key pair; the alias is still absent.
  - The backend lives in `~/888buyer-backend` for each user, with `prod.db` in that dir.
  - `sqlite3` is at `/usr/bin`, and the backup script is at `~/bin/prod-backup.sh`.
  - The PM2 logs are `~/.pm2/logs/888buyer-backend-{out,err}-0.log`, not the paths in `ecosystem.config.cjs`.
- **Runbook gotchas:**
  - `sudo -iu prod bash -lc` resolves Node v12, because nvm only loads in an interactive shell. Run `sudo -u prod -H bash` with `source ~/.nvm/nvm.sh`, and feed scripts through a heredoc, not a quoted `-c` string.
  - When the bind address changes, use `pm2 restart`, never `pm2 reload`. A reload fails with `EADDRINUSE` (reproduced on `node:24.22.1-slim`).
