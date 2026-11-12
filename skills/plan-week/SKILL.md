---
name: plan-week
description: "Trigger: plan week, sprint planning, weekly plan, planear semana. Propose Camilo's weekly allocation and Current Sprint cards per project, then move approved cards in Odoo."
license: Apache-2.0
metadata:
  author: "caoh29"
  version: "1.0"
---

# plan-week

## Activation Contract

Load when Camilo asks to plan the week or sprint, or on the first working day of a Sunday–Saturday
sprint. Projects come from `_workflow/projects.yaml` (`reckn`, `nomina`, `buyer`).
`DEV_SKILLS` = env `DEV_SKILLS`, else two levels above this file's real path, else
`C:/Users/crono/GIT/dev-skills`.

## Hard Rules

1. Read-only until the user approves. No Odoo write before an explicit OK on the exact card list.
2. Allocation % is the user's call: propose with evidence, then ASK. He works on projects in
   parallel across AI subscriptions, so % is attention, not exclusive hours.
3. Odoo writes only through llm-wiki `odoo.py` as in `DEV_SKILLS/_workflow/odoo-writes.md`;
   read back every write. Never delete, never edit a description.
4. Wiki/guidance facts that contradict live Odoo/git are flagged and a fix is proposed
   (`_workflow/knowledge-routing.md`), never silently used.
5. Never print credentials; check presence only.

## Decision Gates

| Situation | Action |
|---|---|
| Brief missing or older than today | Run `python DEV_SKILLS/_workflow/collect_brief.py --project all` first |
| A source shows `unavailable` | Continue, list the gap in the proposal |
| Project blocked (waiting on client, no access, empty Intake and Current Sprint) | Propose low %, name the blocker and who unblocks it |
| Cards exceed capacity | Cut from the bottom of the priority order; list what was cut |
| User changes % or cards | Re-propose once with the change, then STOP again |

## Execution Steps

1. Catch up `engram_sync: pending` files per `_workflow/sync_state.md`.
2. Ensure fresh briefs, then read each `state/<p>/brief-*.md` (today), the previous
   `state/<p>/sprint-*.md`, and last week's hours from the brief.
3. Detect blocked projects, empty Intake, carry-over (unfinished In Progress / Current Sprint).
4. Propose allocation % per project with evidence (hours last week, open cards, deadlines,
   client asks). ASK the user to confirm or adjust. STOP.
5. Per project, propose Current Sprint cards within the confirmed capacity, ordered by: explicit
   client requirement, dependency sequence (blockers first), then complexity (small first when
   tied). Use `references/allocation.md`. STOP for approval.
6. On OK: `move_stage(..., "Current Sprint")` per card, read back stage and sprint tag.
7. Write `state/<p>/sprint-YYYY-Www.md` from `assets/sprint-template.md`, then mirror to Engram
   (`<p>/sprint`) per `sync_state.md`.

## Output Contract

- Allocation table: project, %, evidence, blocker.
- Per project card table: #, Odoo link, card, size, reason; then a "cut" list.
- After writes: one line per card read back from Odoo (stage, sprint tag), plus state file path
  and `engram_sync` value.

## References

- `references/allocation.md` — capacity, priority and blocked-project heuristics.
- `assets/sprint-template.md` — sprint state file.
- `../../_workflow/odoo-writes.md`, `../../_workflow/sync_state.md`,
  `../../_workflow/knowledge-routing.md`, `../../_workflow/projects.yaml`.
