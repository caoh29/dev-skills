# <Project> <batch topic> (<source, e.g. "from Odoo 3528" or "call of 2026-11-11">): one prompt per session

Ordered from least to most complex, dependencies first. Each file is self-contained: paste it
into a new session in the runtime shown. Decision records go in `decisions/<odoo-id>.md`; a
builder never starts before its planner's decision record exists.

| # | File | Odoo | Card | Size | Runtime |
|---|---|---|---|---|---|
| 01 | `01-<id>-<slug>.md` | [<id>](<task_url>) | <card title> | XS — <reason> | OpenCode Go / Gemini |
| 02 | `02-<id>-<slug>-planner.md` | [<id>](<task_url>) | <card title> | M — <reason> | Claude |
| 02 | `02-<id>-<slug>-builder.md` | [<id>](<task_url>) | <card title> | M | OpenCode / Gemini |

**Waiting on <client>:** <NN (id)> — <what decision>.
**Not prompted:** <items with no card yet, and why>.
