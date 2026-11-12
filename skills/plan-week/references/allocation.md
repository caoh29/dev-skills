# Allocation heuristics

## Capacity

- Default week: 5 working days (Mon–Fri) inside the Sun–Sat sprint, about 40 h logged.
  Use last week's logged hours from the briefs as the honest baseline, not the ideal.
- Subtract known fixed load first: standup (#1516, 15 min/day), client calls visible in Fathom,
  deploy days (a Reck'N promotion or an 888buyer manual release costs 0.5–1 day).
- Allocation % is attention share. Because AI sessions run in parallel, the sum of card sizes can
  exceed the hours; cap at roughly 1.5x the hours for the project and say so.
- llm-wiki `scripts/projects.json` → `odoo.capacity` holds board capacity (Reck'N 80 h/wk over 2
  lanes). That is team capacity, not Camilo's; cite it only as context.

## Sizes (same ladder as task-prompt)

| Size | Meaning | Rough hours |
|---|---|---|
| XS | one component, one repo | ≤2 |
| S | one repo, maybe one backend field | 2–4 |
| M | two repos or a new endpoint | 4–12 |
| L | three repos, many screens, money/auth | 12–32 |
| SDD | needs proposal/spec/design (always on Mi Nómina) | per SDD tasks |

## Priority order inside a project

1. A client explicitly asked for it this week (chatter, Fathom title, call notes) or it has a
   deadline inside the sprint.
2. It unblocks other cards (dependency chains such as an epic's ordered cards) or a release.
3. Carry-over already In Progress / In Review (finish before starting).
4. Smaller first when otherwise tied, so the week ships something early.

Cards marked "WAITS ON <client>" in a prompt README or chatter are not sprint candidates until
the decision is recorded; list them as blocked.

## Blocked or empty project

- Signals: no assignable card in Intake/To do/Current Sprint, every candidate waits on the client,
  missing access (SSH key, env files), or a source unavailable for Odoo.
- Propose 0–10% and a concrete unblock action (who, what message). Drafting a message for the
  user to send is fine; sending it is not.

## Evidence line format

`reckn 50% — 24.9 h last week; 3 In Progress carry-over (#3588, #3590, #3593); Alex call Tue asks
for COP format (#3595); release planned Wed.`
