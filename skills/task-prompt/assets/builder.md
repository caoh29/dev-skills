<!-- Builder prompt (M/L/SDD). File: NN-<odooid>-<slug>-builder.md
Layout: context-<project>.md, rules-block.md, then this section after a `---` line.
Runtime: OpenCode or Gemini. -->

---

# Task (builder): <PREFIX>-<id> — <card title>

Odoo: <task_url>

**Complexity:** <M|L|SDD>. Prompt <NN> of <total>. Runs after the planner session
`<NN>-<id>-<slug>-planner.md`.

## Before anything

1. Read `<batch_dir>\decisions\<id>.md`. If it does not exist, **stop**: the planner has not
   finished. Do not plan on your own.
2. Check out the branch it names (rule 1 still applies: fetch, status, never over dirty work).
3. Run the RED tests it lists and confirm they fail for the reason it records.
4. <For SDD: read `openspec/changes/<change>/tasks.md`; apply tasks in order and tick them.>

## Do

- Follow "Builder steps" in the decision record, in order.
- Make the RED tests GREEN without editing them. If a test looks wrong, stop and ask Camilo.
- Add tests for any edge case you hit, test first.
- Run the repo checks from the context table, and the e2e scenario when there is UI.
- Commit per slice: `<type>(<scope>): <what> (<PREFIX>-<id>)`.

## Do not

- Decide anything listed under "Open" in the decision record.
- Change scope. New findings go into the decision record under "Notes for later".

## Done when

- [ ] Every RED test from the planner is GREEN, unedited.
- [ ] Repo checks pass (or failures match the clean-branch baseline, shown side by side).
- [ ] E2E evidence recorded when there is UI.
- [ ] Final report delivered (rules block) with the Odoo note.
