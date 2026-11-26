# Learnings

One line each: `- YYYY-MM-DD · <area> · <what to do next time>`. A method, never the case that taught it.

Record each finding once, in the first place that fits:

| You found | Add it to |
|---|---|
| A faster or safer log, PM2, broker or git command | [server.md](server.md) Recipes |
| A useful SQL query, or a PII column to avoid | [db.md](db.md) |
| A Sentry query | [sentry.md](sentry.md) |
| A new resource (a host, a log, a service, an AWS resource) | [server.md](server.md) Map |
| Where the evidence for a recurring symptom lives | [server.md](server.md) Symptom map |
| A fix-mode step that was missing or wrong | [fix-mode.md](fix-mode.md) |
| A trap, a dead end, a time sink none of the above can hold | one line here |

- At most 3 entries per session, counting table rows and lines here together.
- Placeholders only (`<user-id>`, `<order-id>`, `RECKN-<id>`). Never names, emails, ids, amounts, commit hashes, incident dates or counts.
- Past 15 lines, fold the lasting ones into the tables and delete the rest.
- Replace a "verify on first run" note with what you confirmed.
- Commit only this skill's files in dev-skills, as `chore(debug-reckn): learnings`.

- 2026-11-26 · guard · A denied command is final in investigate mode: report it and ask whether to enter fix mode; never split or re-quote it to get past `guard.py`
- 2026-11-26 · logs · Django logs only to the console, so the PM2 `*-out.log` / `*-error.log` files are the app log; there is no Django log file on the box
