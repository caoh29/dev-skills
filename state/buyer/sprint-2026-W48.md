---
project: buyer
kind: sprint
week: 2026-W48
sprint_tag: 2026-Nov-W4
updated_at: 2026-11-23T13:30:00-05:00
engram_sync: done
engram_topic: buyer/sprint
---

# Sprint 2026-Nov-W4 — buyer

## Allocation

| Project | % | Evidence |
|---|---|---|
| buyer | 20% | 1.0 h last week, plus 1.0 h this week. Backend bdead9f was released to prod on 2026-11-23 (PR #24). The WhatsApp PR #23 is open. |

## Committed (moved to Current Sprint, tag 2026-Nov-W4, assigned to Camilo, read back)

| # | Odoo | Card | Size | Why now |
|---|---|---|---|---|
| 1 | [3573](https://odoo.appxcale.com/odoo/action-198/14/tasks/3573) | WhatsApp integration | M | PR #23 is open. It was unassigned and is now assigned to Camilo. |
| 2 | [3395](https://odoo.appxcale.com/odoo/action-198/14/tasks/3395) | Update the backend to Node.js 24.22.1 | S | Security patch. The 2026-11-23 release runbook is fresh. |
| 3 | [3184](https://odoo.appxcale.com/odoo/action-198/14/tasks/3184) | Packing List store search hides the newly added store | S | Small bug. It keeps its old planned start of 2026-09-30. |

## Carry-over from last sprint

- None.

## Cut or blocked

- Assigned to other people: 3077, 2857, 2603 and 2604.

## Risks and stale facts flagged

- 3573: the WhatsApp opt-in decision is still pending (docs commit f126acf).
- 888buyer-frontend sits on `chore/bump-1.2.0`, 1 commit behind `stable`.
