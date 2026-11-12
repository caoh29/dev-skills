# State sync protocol (file first, then Engram)

Personal and episodic workflow state lives in `state/<project>/` of this repo first, and is
mirrored to Engram second. Files are the source of truth; Engram is the searchable copy.
Do not use Claude's local auto-memory (`~/.claude/projects/*/memory`) for this state.

## Files

| File | Written by | Tracked in git |
|---|---|---|
| `state/<p>/brief-YYYY-MM-DD.md` | `_workflow/collect_brief.py` | no (gitignored, regenerated) |
| `state/<p>/sprint-YYYY-Www.md` | plan-week | yes |
| `state/<p>/daily-YYYY-MM-DD.md` | plan-day | yes |
| `state/<p>/facts.md` | any skill, after approval | yes |

`<p>` is a key from `_workflow/projects.yaml` (`reckn`, `nomina`, `buyer`).
`Www` is the ISO week of the sprint's Monday. The sprint itself runs Sunday to Saturday and its
Odoo tag is `YYYY-Mon-WN` (see llm-wiki `wiki/company/ways-of-working.md`, Sprint tags).

## Frontmatter (every tracked state file)

```yaml
---
project: reckn
kind: sprint | daily | facts
date: 2026-11-12          # daily; sprint uses week + sprint_tag
week: 2026-W46            # sprint only
sprint_tag: 2026-Nov-W2   # sprint only
updated_at: 2026-11-12T08:15:00-05:00
engram_sync: done | pending
engram_topic: reckn/daily
---
```

## Write order

1. Write or update the state file. Set `engram_sync: pending`.
2. If an Engram save tool is available (`mem_save` or the runtime's equivalent), save a compact
   summary (not the whole file) with:
   - `topic_key`: `<project>/sprint`, `<project>/daily` or `<project>/facts`;
   - `type`: `decision` for sprint allocations, `discovery` for facts, `config` otherwise;
   - `capture_prompt: false` (automated workflow artifact);
   - content: What / Why / Where (the state file path) / Learned.
3. On success set `engram_sync: done` in the file. On failure or when Engram is absent, leave
   `pending` and say so in one line. Never block the workflow on Engram.

## Catch-up

At the start of plan-week and plan-day, list `state/**/*.md` with `engram_sync: pending` and
retry step 2 for each, oldest first. Report how many synced and how many are still pending.

## Reading back

Prefer the files. Use Engram (`mem_search` with the topic key, then the full observation) only
for history older than the files on disk, or on another machine. When Engram and a file
disagree, the file wins and the Engram copy is re-saved from it.

## Secrets

State files and Engram summaries never contain credentials, `.env` values, tokens, test-account
passwords or client personal data. Reference where a secret lives, never its value.
