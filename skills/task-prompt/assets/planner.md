<!-- Planner prompt (M/L/SDD). File: NN-<id>-<slug>-planner.md; the builder shares the same
NN-<id>-<slug>, and the slug is the branch's (`<PREFIX>-<id>-<slug>`).
Layout: context-<project>.md, rules-block.md, then this section after a `---` line.
Runtime: Claude, through `run-card plan <id>` / `run-card go <id>` (always interactive) or pasted
into a session. The planner writes code only for RED tests. -->

---

# Task (planner): <PREFIX>-<id> — <card title>

Odoo: <task_url> (<stage>, <assignee>)

**Complexity:** <M|L|SDD> — <reason>. Prompt <NN> of <total>. A builder session continues from
your decision record: `<NN>-<id>-<slug>-builder.md`. Branch `<PREFIX>-<id>-<slug>`.

## The problem

<What is wrong or missing, in user terms.>

## Evidence (re-check)

- `<repo>@<integration>:<path>:<line>`: <fact>.

## Your job: plan, pin it with RED tests, record the decision, STOP

1. Re-check the evidence on `origin/<integration>` and report the diagnosis.
2. <For SDD: run explore → propose → spec → design → tasks in `openspec/changes/<change>/`, and
   commit those artifacts as `docs(<scope>): ... (<PREFIX>-<id>)`, never as `test(...)`.>
3. Propose the plan: layers touched per repo, new modules/endpoints/fields, migration (yes/no),
   UI strings, e2e scenario. **STOP for Camilo's OK.**
4. On OK, in every target repo on branch `<PREFIX>-<id>-<slug>` (rule 1):
   - write the failing tests that pin the agreed behaviour; run them and show RED;
   - commit them as **one RED commit per repo** (rule 3):
     `test(<scope>): <what it pins> (<PREFIX>-<id>)`.
5. Write `<batch_dir>\decisions\<id>.md` from the outline below. Then stop; do not implement.

### decisions/<id>.md outline

```
Branch: <PREFIX>-<id>-<slug> (<target repos>)
Base: origin/<integration> @ <target repo shas>
# <PREFIX>-<id> decision
## Decisions
## Contract (endpoints, fields, payload shape, UI states)
## RED tests (path::name -> what it pins), with the RED commit SHA per repo
## Builder steps (ordered, smallest first)
## E2E scenario
## Open (not decided; builder must not decide these)
```

The first two lines are parsed by run-card: keep them first, one per line, naming only the target
repos. Write the `## E2E scenario` steps right under that heading:
- Mobile UI: target the **Mac iOS Simulator (`iPhone 17 Pro`) with `agent-device`** via
  `run-card e2e <id>` (never "Android emulator"), name the QA roles from
  `state/<project>/qa-accounts.local.md` (no passwords), and cover each touched mobile app.
- Coverage matrix: when the card touches payments, pricing, or currency, include both **USD (Stripe
  test)** and **COP (Wompi sandbox)** steps; when it touches UI copy or formatting, include an
  **EN ↔ ES** language check.
- Backend-only: write a short API/test verification instead of leaving `## E2E scenario` empty.

## Done when

- [ ] Camilo approved the plan.
- [ ] One RED commit per target repo, failing for the right reason.
- [ ] `decisions/<id>.md` exists with the exact Branch/Base lines and an `## E2E scenario`, and
      the builder can work from it alone.

## Open

- <undecided rules>
