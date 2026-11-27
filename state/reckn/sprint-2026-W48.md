---
project: reckn
kind: sprint
week: 2026-W48
sprint_tag: 2026-Nov-W4
updated_at: 2026-11-23T13:30:00-05:00
engram_sync: done
engram_topic: reckn/sprint
---

# Sprint 2026-Nov-W4 — reckn

## Allocation

| Project | % | Evidence |
|---|---|---|
| reckn | 75% | 22.4 h last week. On 2026-11-23, Alex asked to prioritise the point fixes to organizer mode and the other modes for the next deploy. Cards 3703-3720 come from the 2026-11-20 call and were created on 2026-11-23. |

## Committed (moved to Current Sprint, tag 2026-Nov-W4, assigned to Camilo, read back)

| # | Odoo | Card | Size | Why now |
|---|---|---|---|---|
| 1 | [3710](https://odoo.appxcale.com/odoo/action-198/2/tasks/3710) | In customer mode, your own event looks exactly as any guest sees it | S | Modes, client priority for the next deploy. One repo. |
| 2 | [3715](https://odoo.appxcale.com/odoo/action-198/2/tasks/3715) | A new venue keeps the placeholder logo and "not premium" until the owner signs out and back in | S | Host-mode bug. Host-app only. |
| 3 | [3712](https://odoo.appxcale.com/odoo/action-198/2/tasks/3712) | User search also finds organizer profiles, with an "Organizer" chip | M | Organizer mode. customer-expo and backend. |
| 4 | [3711](https://odoo.appxcale.com/odoo/action-198/2/tasks/3711) | Organizer events on the map | M | Organizer mode. customer-expo and backend. |
| 5 | [3717](https://odoo.appxcale.com/odoo/action-198/2/tasks/3717) | Organizers can invite app users to their events (premium) | M | Organizer mode. customer-expo and backend. |

## Stretch (moved to Current Sprint, no sprint tag, unassigned)

Camilo fits these in if time is left.
- [3703](https://odoo.appxcale.com/odoo/action-198/2/tasks/3703): referral vouchers in the wallet, plus a push to both people.
- [3704](https://odoo.appxcale.com/odoo/action-198/2/tasks/3704): referral vouchers activate only after a phone and email code, once per device.
- [3705](https://odoo.appxcale.com/odoo/action-198/2/tasks/3705): one venue coupon plus one Reck'N voucher.
- [3706](https://odoo.appxcale.com/odoo/action-198/2/tasks/3706): wallet hub screens.
- [3713](https://odoo.appxcale.com/odoo/action-198/2/tasks/3713): Dues "Go to pay" as a Stripe transfer.
- [3707](https://odoo.appxcale.com/odoo/action-198/2/tasks/3707): order colour in host-app.
- [3708](https://odoo.appxcale.com/odoo/action-198/2/tasks/3708): contact-support entry in the guest app.
- [2860](https://odoo.appxcale.com/odoo/action-198/2/tasks/2860): no-show fee toggle. It was already in Current Sprint and was not touched.

## Carry-over from last sprint

- 2860 No-show fee toggle on free tickets — Current Sprint, now stretch.
- 2446 Styled ticket-purchase confirmation email — Current Sprint, not touched; the merge with 3416 is still undecided.

## Cut or blocked

- 3709: RSVP-only "Host an Event" proposals. Another developer is implementing it.
- Next picks by capacity:
  - 3716: reconcile the venue fields (L, 3 repos).
  - 3714: venue claim fields (M).
  - 3719: Posh/Dice external tickets (L, needs an SMS provider).
- Wait on Alex's priority: 3718, 3720.
- 3646 Negative balance: 4 Opens plus the legal point.
- Assigned to Juan Pablo, so outside Camilo's capacity: 3655, 3663-3671 and 3012.

## Risks and stale facts flagged

- The base organizer and mode cards are still In Review: 3534, 3535, 3536, 3537 and 2833. Changes from Alex's testing may overlap this sprint's cards.
- 3709 (another developer) overlaps Juan Pablo's 3012 (RSVP with no tickets). Coordinate who owns the RSVP flow.
- The 3703-3720 descriptions are derived from the call transcript and were not verified against the code.
