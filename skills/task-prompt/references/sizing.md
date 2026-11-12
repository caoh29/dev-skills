# Sizing a card

Pick the smallest size whose every condition holds. Write the reason after the size, the way
the 2026-11-12 Reck'N batch does: `S — customer-expo, backend already computes the fee`.

| Size | Repos | Scope | Signals that push it up |
|---|---|---|---|
| XS | 1 | one component or function, no API change | — |
| S | 1 (maybe a read-only field in a second) | one screen or endpoint | needs a value from the client → mark WAITS ON |
| M | 2 | new endpoint or contract change, or investigation first (cause unknown) | money, auth, migrations |
| L | 3+ | many screens, cross-app behaviour, money changes | fee formulas, payouts, data migration |
| SDD | any | the repo mandates SDD (Mi Nómina), or requirements are ambiguous enough that a proposal/spec reduces real risk | — |

Rules:

- Money, auth, permissions or migrations: never below M.
- "Investigation first" cards are M even if the fix will be small; the prompt's Do starts with
  the investigation and a STOP.
- A card waiting on a client decision is still prompted when the investigation is useful, but the
  README marks it `WAITS ON <name>` and the prompt's Do stops before changing behaviour.
- Ordering inside the batch: dependencies first, then XS → L.

Runtime mapping (from SKILL.md): XS/S single prompt for OpenCode Go or Gemini; M/L and SDD get
a Claude planner and an OpenCode/Gemini builder linked through `decisions/<odoo-id>.md`.
