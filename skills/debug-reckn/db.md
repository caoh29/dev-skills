# Production database (read-only unless fix mode)

The only login is the app's own (`DATABASE_USER` in the deployed `.env`), which can write. Read-only is therefore enforced by the session: `default_transaction_read_only=on` at connect, `BEGIN READ ONLY` around every query, and the guard refusing write statements before they leave this machine. If `SHOW transaction_read_only` does not print `on`, stop.

The credentials are read on the server, inside the remote command, from the `.env` the deploy writes. Their values never appear in the command text, the output, or this machine.

```bash
P=(ssh reckn-prod)
C='~/actions-runner/_work/reckn-backend/reckn-backend'   # verify on first run (server.md Map)
"${P[@]}" "set -a; . $C/.env; set +a; PGPASSWORD=\"\$DATABASE_PASSWORD\" PGSSLMODE=prefer \
  PGOPTIONS='-c default_transaction_read_only=on -c statement_timeout=60s' \
  psql -X -h \"\$DATABASE_HOST\" -p \"\${DATABASE_PORT:-5432}\" -U \"\$DATABASE_USER\" -d \"\$DATABASE_NAME\" \
  -P pager=off -v ON_ERROR_STOP=1 -c 'BEGIN READ ONLY' -c 'SHOW transaction_read_only' -c '<SELECT …>' -c 'ROLLBACK'"
```

- **Confirmed:** the prod `.env` sources cleanly, but `psql` is **not installed** on the box, and `manage.py dbshell`/`shell` are denied. A DB read in investigate mode needs Camilo to install a client or run the query himself. Still to verify: whether `DATABASE_HOST` is RDS (then `PGSSLMODE=require`).
- `SELECT` only. Never `pg_dump` in investigate mode: it is denied, and a dump of these tables is a copy of every user's PII.
- Select ids, states, flags, counts and timestamps (UTC). Table names are Django defaults `<app>_<model>` (`users_user`, `orders_order`, …): **verify on first run** with `-c '\dt'`.
- Fix mode writes follow [fix-mode.md](fix-mode.md), never this page alone.

## Never select

| Table (verify names) | Columns |
|---|---|
| `users_user` | `email`, `password`, `otp`, `client_id`, `stripe_customer_id` |
| `users_userprofile` | `full_name`, `phone_number`, `dob`, `zipcode`, `bio`, `url`, `id_num`, `profile_image`, `vcf`, `facebook_url`, `twitter_url`, `instagram_url`, `linkedin_url` |
| `users_idcard` and any ID image | every image and number column |
| `users_verificationcode`, `users_passwordresettoken` | `code`, `token_hash` |
| `authtoken_token` / expiring tokens | `key` |
| payments, payouts, wallet, billing | Stripe ids, card fingerprints, bank fields, raw webhook payloads |
| any JSON or free-text column | whole values: extract the one key you need |

Amounts are not PII here (orders, tickets, payouts are business data), but quote them only when the report needs them.

## Useful queries

**Users by role and state:**

```sql
SELECT role, is_active, is_verified, is_blocked, count(*) FROM users_user GROUP BY 1, 2, 3, 4 ORDER BY 5 DESC;
```

**When did it start?** Group the suspect state by week; match the shift to a release with the code-history recipe in [server.md](server.md):

```sql
SELECT date_trunc('week', created_at) AS wk, count(*) AS n_rows, count(DISTINCT <owner column>) AS n_owners
FROM <table> WHERE <filter> AND created_at >= '<start>' GROUP BY 1 ORDER BY 1;
```
