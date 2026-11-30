<!-- Single end-to-end prompt (XS/S). File: NN-<id>-<slug>.md; the slug is the branch's
(`<PREFIX>-<id>-<slug>`).
Layout: context-<project>.md, rules-block.md, then this task section after a `---` line.
Runtime: OpenCode Go or Gemini. It plans and STOPs for Camilo's OK (rule 2), so it needs an
interactive session: run it with `run-card go <id>` (which sends a single straight to an
interactive build) or `run-card build <id> --interactive`, or paste it into a session. Never
`run-card build <id>` without `--interactive`, nor `run-card go <id> --headless`: those run the
runtime headless (`agy -p`, `claude -p`, `opencode run`), the session ends at the STOP, and the
gate fails with no RED commit. -->

---

# Task: <PREFIX>-<id> — <card title in plain English>

Odoo: <task_url> (<stage>, <assignee or unassigned>)

**Complexity:** <XS|S> — <one-line reason>. Prompt <NN> of <total> in this set. Branch
`<PREFIX>-<id>-<slug>`.

## The problem

<What the user sees today vs what they should see. Two to four sentences.>

## Evidence (re-check)

- `<repo>@<integration>:<path>:<line>`: <what the code does>.
- <where it is used / which endpoint feeds it>.

## Do

1. <Investigate the one unknown, if any.>
2. Plan the change, naming the layer it belongs in, and **STOP** for Camilo's OK (rule 2). On OK,
   write `<batch_dir>\decisions\<id>.md` with the Branch/Base lines and the `## E2E scenario`.
3. Write the tests first: <concrete input → expected output>. Run them RED and commit them as one
   RED commit per target repo (rule 3): `test(<scope>): <what it pins> (<PREFIX>-<id>)`.
4. Implement in later `feat`/`fix` commits, without touching the RED test files; then run the
   repo checks from the context table.
5. <If UI: the e2e run to record, following the decision record's `## E2E scenario`.>

## Done when

- [ ] Given <state>, when <action>, then <observable result>.
- [ ] Given <edge case>, when <action>, then <result>.
- [ ] One RED commit and at least one implementation commit per target repo; working trees clean.

## Open

- <undecided business rule, or "None expected. If X, ask.">
