# 888buyer release runbook

Sources: `888buyer-onboarding/03-infra-deploy.md`, `888buyer-onboarding/06-deploy-runbook.md`
(handoff call 2026-08-28, checked against code 2026-09-15), and `888buyer-web/DEPLOY.md` +
`deploy.sh` on `stable` (read 2026-11-12). Host, user and key are **referenced, not copied**:
read them from those docs or `~/.ssh/config` at run time.

## Topology (from 03-infra-deploy.md)

One VM runs both environments as separate OS users, PM2 apps, ports and nginx vhosts:

| Env | OS user | PM2 app | Port | API host | Backend branch |
|---|---|---|---|---|---|
| staging | `dev` | `888buyer-backend` | 3000 | `api.888cargo.com` | `staging` (backend only) |
| production | `prod` | `888buyer-backend-prod` | 3001 | `api-prod.888cargo.com` | `stable` |

Web releases: `/var/www/888buyer-frontend/<mode>/releases/<id>`, `current` symlink, last 5 kept.
There is no production web hostname yet (doc 03, DNS section).

## Verify on first run (not confirmed for this machine)

| Item | Status 2026-11-12 | How to confirm (read-only) |
|---|---|---|
| SSH access for Camilo | doc 06: key "still pending"; Workbench works. A local key file named for 888buyer exists in `~/.ssh` (name only checked) | `ssh -o BatchMode=yes <target> true` |
| `~/.ssh/config` alias `fivec-vps-droplet` | **absent** (no `~/.ssh/config` on this machine) | create it per `DEPLOY.md`, or pass `--host/--key` |
| `.env.staging` / `.env.production` in `888buyer-web/` | doc 06: missing, ask Gian | `test -f` by name only |
| Backend checkout path on VM | doc 06: `~/888buyer-backend` under each OS user | `ssh <t> 'sudo -iu prod test -d ~/888buyer-backend && echo ok'` |
| SQLite prod DB path | doc 03 names `prod.db`; path not documented | read `DATABASE_URL` **key presence** only; locate with `ls` of the backend dir, never print `.env` |
| `sqlite3` CLI on VM | used by the backup cron (doc 03) | `command -v sqlite3` |
| Backup script | `888buyer-backend/scripts/prod-backup.sh` (doc 03) | read it locally on `stable` |
| Fathom account for Five C calls | unknown | check titles in the brief |

## §0 Access

Git Bash: prefix SSH with `MSYS_NO_PATHCONV=1` so `/home/...` paths are not rewritten.
Target is the alias `fivec-vps-droplet` if configured, else `root@<host from doc 03>` with
`-i ~/.ssh/<key>`. If BatchMode SSH fails: STOP; offer the Alibaba Workbench route (Console →
instance → Connect) where Camilo pastes the commands himself.

## §1 Preflight (read-only)

```bash
for R in 888buyer-backend 888buyer-web 888buyer-frontend; do
  git -C $R fetch --quiet origin stable
  git -C $R log --oneline --no-merges -20 origin/stable
done
git -C 888buyer-backend diff --name-only <deployed-sha>..origin/stable -- prisma/migrations
ssh <t> 'sudo -u prod -H bash -c "source ~/.nvm/nvm.sh && cd ~/888buyer-backend && git rev-parse --short HEAD && git status -sb | head -1 && pm2 ls"'
gh -R DevSoft88Cargo/<repo> pr list --base stable --state merged --limit 20 --json number,title,mergedAt
```

`<deployed-sha>` is the HEAD printed by the SSH line. Cards: `rg -o "(BUYER|odoo)-[0-9]+"` over the
commit subjects. New env names: diff for `process.env.[A-Z_]+` (backend) and `VITE_[A-Z_]+`
(web); confirm each exists on the server `.env` with `grep -c '^NAME=' .env` (count only).

## §2 Backup (before any backend change)

Prefer the committed script if it fits (read `scripts/prod-backup.sh` first). Otherwise, as the
`prod` user, in the directory holding the DB:

```bash
TS=$(date -u +%Y%m%dT%H%M%SZ)
sqlite3 prod.db ".backup 'backups/prod-$TS.db'"
sqlite3 "backups/prod-$TS.db" "PRAGMA integrity_check;"     # must print exactly: ok
ls -l "backups/prod-$TS.db"
```

Abort the release unless the integrity check prints `ok`. Report the backup path.

## §3 Backend (on the VM)

```bash
sudo su - prod                  # staging: sudo su - dev, branch staging, app 888buyer-backend
cd ~/888buyer-backend
git checkout stable && git pull
pnpm install                    # only if package.json / pnpm-lock.yaml changed
pnpm prisma:migrate:prod        # only if the release has new migration files
pnpm build                      # prisma generate && tsc
pm2 restart 888buyer-backend-prod
pm2 ls                          # online, uptime reset
```

Env-only change: `pm2 restart` without rebuilding. Crash-loop: `pm2 stop <name>`, read
`~/.pm2/logs/<name>-err.log`, STOP.

## §4 Web (from Camilo's machine)

```bash
cd 888buyer-web && git checkout stable && git pull
./deploy.sh --mode production                  # alias fivec-vps-droplet
./deploy.sh --mode production --host <user@host> --key ~/.ssh/<key>   # without the alias
```

`deploy.sh` builds locally (`pnpm install --frozen-lockfile && pnpm build --mode <mode>`),
uploads (rsync, or tar over ssh on Windows Git Bash), flips `current`. Release id ends in
`-dirty` if the tree is dirty: do not deploy dirty for production. Rollback = repoint `current`
to a previous release directory (propose only).

## §5 Health

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://api-prod.888cargo.com/     # verify the path on first run
ssh <t> 'sudo -u prod -H bash -c "source ~/.nvm/nvm.sh && pm2 ls"'
```

**Node on the VM (confirmed 2026-11-23).** nvm loads only in an interactive shell's `.bashrc`. `bash -lc`
and plain `sudo -iu <user> <cmd>` resolved the system Node 12 while it was installed, and fail with
`env: node: not found` once it is purged. Always `source ~/.nvm/nvm.sh` before `pm2`/`pnpm`. For
multi-line remote scripts, pipe a heredoc into `sudo -u prod -H bash`; a quoted `-c` string gets mangled.
For a release that changes the bind address use `pm2 restart`, never `pm2 reload`: reload fails with
`EADDRINUSE` while the old listener is still open.

## §6 Mobile (`888buyer-frontend`)

Bump `version` in `app.config.ts` (iOS and Android together) past what is live in the App Store;
build number is remote auto-increment on iOS profiles only. Profiles: `ios-preview`,
`ios-production`, `android-preview`, `android-production` (Android ships by Expo link; no Play
account). Run through the `eas-release` skill; `eas submit --platform ios` is a separate step.
Builds can take hours on the free queue. App Store release stays manual.

## Known doc conflicts (propose fixes)

- Doc 03 says web upload is `rsync`; `DEPLOY.md` (newer) adds a tar-over-ssh fallback and
  `--host/--key` flags for Windows.
- Doc 03 names `app.config.js`; the repo has `app.config.ts` (doc 06 already notes this).
- Doc 06 notes the 1.1.4 bump was never committed; the local `888buyer-frontend` checkout is on
  `chore/bump-1.2.0`, so check `app.config.ts` on `origin/stable` and what TestFlight holds.
- The agreed design said "backend git pull + pm2 restart" and "frontend/web build local + copy";
  the docs add `pnpm install` / `prisma migrate deploy` / `pnpm build`, and "frontend" is the
  mobile app (EAS), not a web bundle. This runbook follows the docs.
