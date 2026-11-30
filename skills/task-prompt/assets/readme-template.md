# <Project> <batch topic> (<source, e.g. "from Odoo 3528" or "call of 2026-11-11">): one prompt per session

Ordered from least to most complex, dependencies first. Each file is self-contained: paste it
into a new session in the runtime shown, or run it with run-card (below). Decision records go in
`decisions/<id>.md`; a builder never starts before its planner's decision record exists.

| # | File | Odoo | Card | Size | Runtime |
|---|---|---|---|---|---|
| 01 | `01-<id>-<slug>.md` | [<id>](<task_url>) | <card title> | XS — <reason> | OpenCode Go / Gemini |
| 02 | `02-<id>-<slug>-planner.md` | [<id>](<task_url>) | <card title> | M — <reason> | Claude |
| 02 | `02-<id>-<slug>-builder.md` | [<id>](<task_url>) | <card title> | M | OpenCode / Gemini |

**Waiting on <client>:** <NN (id)> — <what decision>.
**Not prompted:** <items with no card yet, and why>.

## run-card

Every prompt follows the run-card contract (`C:/Users/crono/GIT/dev-skills/_workflow/run_card.py`):
- the branch is `<PREFIX>-<id>-<slug>`, the slug being the file name's;
- each prompt's Repositories table lists exactly its target repos in backticks;
- planners (and singles, after approval) write `decisions/<id>.md` starting with
  `Branch: <PREFIX>-<id>-<slug> (<repos>)` and `Base: origin/<integration> @ <repo> <sha>, ...`,
  plus an `## E2E scenario` section;
- in every target repo, the failing tests land first as one `test(<scope>): ... (<PREFIX>-<id>)`
  commit, implementation commits follow, and the RED test files are never modified afterwards.

Run a planner/builder pair with `run-card go <id>` (interactive planner, then the builder, then
the gate), or `run-card plan <id>` and later `run-card build <id>`. Run a single with
`run-card go <id>`: it goes straight to an interactive build, which the single needs because it
stops for an OK after planning. Never run a single with `run-card build <id>` without
`--interactive`, nor with `run-card go <id> --headless`.
