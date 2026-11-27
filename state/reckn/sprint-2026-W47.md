---
project: reckn
kind: sprint
week: 2026-W47
sprint_tag: 2026-Nov-W3
updated_at: 2026-11-17T09:10:00-05:00
engram_sync: done
engram_topic: reckn/sprint
---

# Sprint 2026-Nov-W3 — reckn

## Allocation

| Project | % | Evidence |
|---|---|---|
| reckn | 90% | 37.6 h last week; 3 In Progress carry-over (#3597, #3591, #3585); 2026-11-13 Alex call sets the week: Spanish translation + fee fixes for the final TestFlight build ~2026-11-18/19, production 2026-11-20/21 or 2026-11-23 at the latest (#2034, #424). |
| nomina | 10% | 1.0 h last week; 16 cards In Review waiting on Fabiola's feedback. |
| buyer | 0% (stretch) | 0 h last week; only end of week if time and tokens remain (#3395 first). |

## Committed (Current Sprint, read back)

Ordered. Only #3621 was moved this sprint; the rest already sat in Current Sprint / In Progress / Continuous.

| # | Odoo | Card | Size | Why now |
|---|---|---|---|---|
| 1 | [424](https://odoo.appxcale.com/odoo/action-198/2/tasks/424) | Language translation across the apps (full Spanish, both apps) | L | Alex: main focus of the week; must be in the final TestFlight build. Continuous stage, not moved. |
| 2 | [3597](https://odoo.appxcale.com/odoo/action-198/2/tasks/3597) | Staging payment rows say "requires payment method" while Stripe shows the charge | XS | Carry-over, fix committed; push + PR left. |
| 3 | [3595](https://odoo.appxcale.com/odoo/action-198/2/tasks/3595) | COP amounts shown with a dollar sign across the apps | M–L | Currency fix for the build; Colombia live early December. |
| 4 | [3586](https://odoo.appxcale.com/odoo/action-198/2/tasks/3586) | Venue share off by one cent between order paths | M | Pending fee fix. |
| 5 | [3621](https://odoo.appxcale.com/odoo/action-198/2/tasks/3621) | Dashboard Payouts: Colombian label, COP, admin create/resend | M | New from the Alex call; Wompi payouts ship in this release. Moved Intake → Current Sprint, assigned to Camilo, tag 2026-Nov-W3 (read back). |
| 6 | [3585](https://odoo.appxcale.com/odoo/action-198/2/tasks/3585) | Share menu quotes a Colombian venue in USD | S | Carry-over; dashboard part shipped. |
| 7 | [3584](https://odoo.appxcale.com/odoo/action-198/2/tasks/3584) | Legacy "Send A Reck'N" pays the venue whole dollars | S | Fee fix, small. |

## Carry-over from last sprint

- 3591 Tip percentage on three bases — In Progress, not fitted before the build; swap for 3584 if it counts as a "fee fix".
- 2446 Styled ticket-purchase confirmation email — Current Sprint, last in line.

## Cut or blocked

- 3620 Mode-switch banner + avatar on Wallet — capacity; first pick if translation ends early.
- 454 Admin push "Users" also reaches hosts — capacity, small bug, not in the release.
- 3416 / 2446 Purchase email — Alex: no QR, Reck'N branding; the two cards describe the same email, merge undecided.
- 3608 Venue pays the card fee on ticket refunds — waits on Alex's explicit approval (financial logic doc).

## Risks and stale facts flagged

- 3592 was listed under Intake in the 08:33 brief but read back as "In review" (tag 2026-Nov-W2) at 09:15; no move needed.
- Final TestFlight build is 1–2 days out; translation is the critical path.
