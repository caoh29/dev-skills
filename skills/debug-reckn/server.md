# Server: map, symptoms, recipes, AWS

Lines marked **verify on first run** were written from the repository and the wiki, without access to the box. Confirm them once and fix this file.

## SSH aliases (one-time, `~/.ssh/config`)

Host addresses stay on this machine. Both keys are admin; the guard is what keeps a session read-only.

```
Host reckn-prod
  HostName <prod-ec2-public-dns-or-ip>
  User <runner-user>
  IdentityFile ~/.ssh/Reckn-Prod.pem
  IdentitiesOnly yes
  BatchMode yes
Host reckn-dev
  HostName <staging-ec2-public-dns-or-ip>
  User <runner-user>
  IdentityFile ~/.ssh/Reckn-Dev.pem
  IdentitiesOnly yes
  BatchMode yes
```

`<runner-user>` is the account that runs the GitHub runner and PM2 (EC2 Ubuntu default `ubuntu`; **verify on first run**: `ps -eo user,cmd | grep -E 'Runner.Listener|PM2' | grep -v grep`).

## Map

| What | Where |
|---|---|
| Public hosts | prod `app.reckn.us` (API), `admin.reckn.us` (dashboard, S3 + CloudFront); staging `reckn-test.reckn.us`, `testing.reckn.us` |
| Edge | AWS ALB (`reckn-lb-…elb.amazonaws.com` in `ALLOWED_HOSTS`) → EC2 `:8000`; ALB health `GET /health/alb` |
| Processes | PM2 (`ecosystem.config.js`): `reckn-backend` (`sync_ticket_stock`, then Gunicorn + Uvicorn workers, 4 workers, `--timeout 0`), `reckn-worker` (Celery), `reckn-beat` (Celery beat). `time: true` prefixes every line with a timestamp |
| Logs | `~/.pm2/logs/reckn-{backend,worker,beat}-{out,error}.log`. Django logs only to the console (`StreamHandler`), so PM2 files are the app log; Gunicorn access lines are in `reckn-backend-out.log` |
| Checkout and `.env` | prod `$C` = `/home/ubuntu/reckn-runner/_work/reckn-backend/reckn-backend` (`.env` written by the Infisical step on every deploy), virtualenv `/home/ubuntu/reckn-runner/_work/reckn-backend/venv`; runner and PM2 run as `ubuntu` |
| HTTP access log | nginx in front of Gunicorn: prod `/var/log/nginx/access.log*`, staging `/var/log/nginx/reckin_access.log*` (14 days, readable by `ubuntu`). Each line ends with `"<user-agent>" xff="<client-ip>"`: `ReckN/<build>` = customer iOS, `ReckNHost/<build>` = host app, `okhttp` = Android. Read with `zcat -f` and pipes only; a remote `>` (even to `/tmp`) is denied |
| Database | Postgres from `DATABASE_HOST` in that `.env`. A CA bundle `us-east-1-bundle.pem` ships in `Reckn/settings/`, which suggests RDS (**verify on first run**: host name ends in `rds.amazonaws.com` or is local) |
| Broker, cache | RabbitMQ (`BROKER_URL`), Redis (`REDIS_URL`): local services or managed (**verify on first run**) |
| Media | S3 bucket from `AWS_STORAGE_BUCKET_NAME`, `us-east-1` |
| Deploys | `.github/workflows/deployment.yml`: merge into `staging` / `main` → migrate → `pm2 startOrReload` → health check. Deployed code = `origin/main` (prod), `origin/staging` |
| Time | Django `TIME_ZONE = 'UTC'`; PM2 timestamps use the server clock (**verify on first run**: `date +%Z`) |

## Symptom map

| Symptom | Where its evidence lives |
|---|---|
| 502/503 from the ALB, "app is down" | `pm2 ls` (status, restarts, uptime); `reckn-backend-error.log`; `free -m` and `journalctl -k` for OOM; ALB target health needs AWS read access |
| A 500 on one endpoint | `reckn-backend-error.log` traceback at that minute, then Sentry for the same transaction |
| Push, report or auto-checkout never happened | `reckn-worker-out.log` / `-error.log` for the task name (`process_report_task`, `checkout_user`, `send_message_to_role`, `open_establishment`, `checkout_user_by_distance`); `reckn-beat-out.log` for the schedule; queue depth with `rabbitmqctl list_queues` |
| Ticket stock wrong after a deploy | `sync_ticket_stock` runs at every `reckn-backend` start: first lines of `reckn-backend-out.log` after the restart |
| Payment, payout or Stripe Connect state wrong | the order and payment rows ([db.md](db.md)), then the Stripe Dashboard (read only, human) |
| Deploy broke something | `gh run list -R appxcale-reckn-org/reckn-backend --limit 5`, the deploy run log, then `git log origin/main` |

## Recipes

```bash
P=(ssh reckn-prod)          # staging: (ssh reckn-dev)
# Redaction filter: pipe EVERY log read through it. Masks emails, IPs, JWTs, bearer tokens and long digit runs.
R='sed -E "s/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]+/[EMAIL]/g; s/([0-9]{1,3}\.){3}[0-9]{1,3}/[IP]/g; s/eyJ[A-Za-z0-9._-]+/[JWT]/g; s/(Token|Bearer) [A-Za-z0-9._-]+/\1 [TOKEN]/g; s/[0-9]{9,}/[NUMBER]/g" | cut -c1-240'
L='~/.pm2/logs'
C='~/actions-runner/_work/reckn-backend/reckn-backend'   # checkout holding .env (verify on first run)
```

**Process state:** `"${P[@]}" 'pm2 ls --no-color; pm2 describe reckn-backend --no-color | grep -E "status|restarts|uptime|created at"'`

**Recent errors:** `"${P[@]}" "tail -n 80 $L/reckn-backend-error.log | $R"`

**500s by path** (Gunicorn access lines):

```bash
"${P[@]}" "grep -hE '\" 5[0-9]{2} ' $L/reckn-backend-out.log | grep -oE '(GET|POST|PUT|PATCH|DELETE) /[^ ?]*' | sed -E 's#/[0-9]+#/:id#g' | sort | uniq -c | sort -rn | head"
```

**A Celery task's runs:** `"${P[@]}" "grep -h '<task_name>' $L/reckn-worker-out.log | grep -E 'received|succeeded|failed|retry' | tail -n 30 | $R"`

**Queue depth:** `"${P[@]}" 'rabbitmqctl list_queues name messages consumers 2>&1 | head'` (needs the runner user in the `rabbitmq` group or a local `.erlang.cookie`; if denied, use the management API read-only, never `sudo`).

**Redis health:** `"${P[@]}" 'redis-cli -u "$(grep -E "^REDIS_URL=" '"$C"'/.env | cut -d= -f2-)" INFO keyspace'`. The URL is read inside the remote command and never printed.

**Health:** `curl -s -o /dev/null -w "%{http_code}\n" https://app.reckn.us/health/alb` (public reachability **verify on first run**) and `"${P[@]}" 'curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/health/alb'`.

**Wide scans:** run with `run_in_background`, redirect to the session scratchpad outside the quotes, count from that file.

**Code history:** `git -C <reckn-backend> log origin/main --oneline -S'<literal>' -- <file>`; `git merge-base --is-ancestor <commit> origin/main && echo shipped`.

## AWS (pending access)

No AWS CLI profile exists today, so ALB, CloudWatch, RDS and S3 metadata are out of reach. Never substitute the app's `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` from `reckn-backend/.env`: the guard denies any production command naming them. When a read-only SSO profile exists:

```bash
AWS_PAGER='' aws sts get-caller-identity --profile reckn-readonly --query Arn --output text   # must contain ReadOnlyAccess
aws elbv2 describe-target-health --profile reckn-readonly --target-group-arn <arn>
aws logs filter-log-events --profile reckn-readonly --log-group-name <group> --start-time <ms> --end-time <ms> --filter-pattern '"<marker>"'
```

If the profile is expired, ask Camilo to run `aws sso login --profile reckn-readonly`; the agent never logs in.
