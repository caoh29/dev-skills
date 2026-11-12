---
name: plan-day
description: "Trigger: plan day, today, daily, standup, qué hago hoy. Recap yesterday, propose hours and standup, pick today's cards, then chain to task-prompt."
license: Apache-2.0
metadata:
  author: "caoh29"
  version: "1.0"
---

# plan-day

## Activation Contract

Load when Camilo asks what to do today, wants his daily/standup, or starts his workday.
`DEV_SKILLS` = env `DEV_SKILLS`, else two levels above this file's real path, else
`C:/Users/crono/GIT/dev-skills`. Projects and repos come from `_workflow/projects.yaml`.

## Hard Rules

1. Five steps, in order. Each step that writes (hours, standup, card moves) STOPS for an explicit
   OK, then reads back from Odoo. A skipped step is said out loud.
2. Writes only through llm-wiki tools: `log-time` skill for hours, `tools/odoo-api/daily.py` for
   the standup line, `odoo.py` per `DEV_SKILLS/_workflow/odoo-writes.md` for moves.
3. Never assign over someone else: `schedule_task(owner=)` replaces assignees; ask first.
4. Never write meetings into Odoo here; offer the `to-odoo` (or `meeting-to-odoo`) skill instead.
5. No credentials in output. Fathom content is titles/ids only unless the user opens a meeting.

## Decision Gates

| Situation | Action |
|---|---|
| No brief for today | Run `python DEV_SKILLS/_workflow/collect_brief.py --project all` |
| Monday and no `sprint-*.md` for this week | Suggest plan-week first; continue only if told to |
| Yesterday already fully logged in Odoo | Skip step 2, say so |
| New Fathom meeting not reflected in any card's chatter | Offer `/to-odoo` with that meeting id |
| Card already assigned to someone else | Do not take it; ask |

## Execution Steps

1. **Recap.** From today's briefs: yesterday's commits, open PRs, card stages, unfinished In
   Progress. List new Fathom meetings and check whether their action items reached Odoo (card
   chatter dated after the meeting); offer `/to-odoo` for those that did not.
2. **Hours.** Propose yesterday's timesheet rows via the `log-time` reconstruct branch (it reads
   what is already logged first). STOP for approval; it writes and reads back.
3. **Standup.** Draft from `assets/standup-template.md` (yesterday / today / blockers, English,
   ≤8 lines). On OK run `python <WIKI>/tools/odoo-api/daily.py` (15 min on #1516) and report its
   DONE line. Post the text as a note on #1516 only if Camilo asks; otherwise he pastes it.
4. **Today's cards.** Propose 1–4 cards from the current `sprint-*.md` and allocation, carry-over
   first. On OK: `move_stage(..., "In Progress")` and self-assign if unassigned; read back stage,
   assignees and `planned_date_start`.
5. **Prompts.** Offer the `task-prompt` skill for the chosen card ids.

Then write `state/<p>/daily-YYYY-MM-DD.md` (one per project touched) from
`assets/daily-template.md` and mirror to Engram (`<p>/daily`) per `_workflow/sync_state.md`.

## Output Contract

- Step 1: recap bullets per project, then "meetings not in Odoo" list.
- Steps 2–4: the proposal table, the STOP question, then read-back lines after writes.
- End: daily state file paths, `engram_sync` values, and the chained task-prompt offer.

## References

- `assets/standup-template.md`, `assets/daily-template.md`.
- `../../_workflow/odoo-writes.md`, `../../_workflow/sync_state.md`,
  `../../_workflow/knowledge-routing.md`.
- Skills: `log-time`, `to-odoo`, `task-prompt` (if available in this runtime).
