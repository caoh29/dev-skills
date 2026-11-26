# Sentry (read-only)

`Reckn/settings/common.py` holds the single `sentry_sdk.init`; `utils/sentry.py` decides whether a process sends and under which `environment` (`SENTRY_DSN`, `SENTRY_ENVIRONMENT`; development never sends). The local `reckn-backend/.env` has the key `SENTRY_DSN`. **Verify on first run:** the organisation and project slugs, and whether events carry a `release`.

## Token

A read-scoped auth token (`org:read`, `project:read`, `event:read`), created by Camilo in Sentry, kept in a git-ignored file outside every repo:

```
# C:/Users/crono/GIT/dev-skills/state/reckn/.env.sentry   (ignored by the dev-skills .gitignore pattern .env.*)
SENTRY_AUTH_TOKEN=<read-scoped token>
SENTRY_ORG=<org slug>
SENTRY_PROJECT=<project slug>
SENTRY_URL=https://sentry.io
```

Check presence by key name only: `grep -c '^SENTRY_AUTH_TOKEN=.' C:/Users/crono/GIT/dev-skills/state/reckn/.env.sentry`. Never print the file or the variables. Missing: ask Camilo; the agent never creates tokens.

## Recipes

`GET` only. The file is loaded in a subshell, so values never appear in the command text.

```bash
S(){ ( set -a; . C:/Users/crono/GIT/dev-skills/state/reckn/.env.sentry; set +a
       curl -sf -H "Authorization: Bearer $SENTRY_AUTH_TOKEN" "$SENTRY_URL/api/0/$1" ); }
S "projects/\$SENTRY_ORG/\$SENTRY_PROJECT/issues/?query=is:unresolved%20environment:production&statsPeriod=24h&sort=freq" \
  | jq -r '.[] | [.shortId, .count, .userCount, .lastSeen, .culprit, (.title|.[0:120])] | @tsv'
S "organizations/\$SENTRY_ORG/issues/<issue-id>/events/latest/" \
  | jq -r '(.tags[] | select(.key=="release" or .key=="environment" or .key=="transaction") | "\(.key)=\(.value)"),
           (.entries[] | select(.type=="exception") | .data.values[] | .type + ": " + (.value|.[0:160]),
            (.stacktrace.frames[-5:][] | "  \(.filename):\(.lineNo) \(.function)"))'
```

Never print `request.data`, `user`, `contexts` or breadcrumbs whole. Use `environment:staging` for staging.
