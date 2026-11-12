<!-- Planner prompt (M/L/SDD). File: NN-<odooid>-<slug>-planner.md
Layout: context-<project>.md, rules-block.md, then this section after a `---` line.
Runtime: Claude. The planner writes code only for RED tests. -->

---

# Task (planner): <PREFIX>-<id> — <card title>

Odoo: <task_url> (<stage>, <assignee>)

**Complexity:** <M|L|SDD> — <reason>. Prompt <NN> of <total>. A builder session continues from
your decision record: `<NN>-<id>-<slug>-builder.md`.

## The problem

<What is wrong or missing, in user terms.>

## Evidence (re-check)

- `<repo>@<integration>:<path>:<line>`: <fact>.

## Your job: plan, pin it with RED tests, record the decision, STOP

1. Re-check the evidence on `origin/<integration>` and report the diagnosis.
2. <For SDD: run explore → propose → spec → design → tasks in `openspec/changes/<change>/`.>
3. Propose the plan: layers touched per repo, new modules/endpoints/fields, migration (yes/no),
   UI strings, e2e scenario. **STOP for Camilo's OK.**
4. On OK, on branch `<PREFIX>-<id>-<slug>` (rule 1):
   - write the failing tests that pin the agreed behaviour; run them and show RED;
   - commit them as `test(<scope>): pin <behaviour> (<PREFIX>-<id>)`.
5. Write `<batch_dir>\decisions\<id>.md` from the outline below. Then stop; do not implement.

### decisions/<id>.md outline

```
# <PREFIX>-<id> decision
Branch: <PREFIX>-<id>-<slug> (per repo)    Base: origin/<integration> @ <sha>
## Decisions
## Contract (endpoints, fields, payload shape, UI states)
## RED tests (path::name -> what it pins)
## Builder steps (ordered, smallest first)
## E2E scenario
## Open (not decided; builder must not decide these)
```

## Done when

- [ ] Camilo approved the plan.
- [ ] RED tests are committed and fail for the right reason.
- [ ] `decisions/<id>.md` exists and the builder can work from it alone.

## Open

- <undecided rules>
