<!-- Builder prompt (M/L/SDD). File: NN-<id>-<slug>-builder.md, same NN-<id>-<slug> as the planner.
Layout: context-<project>.md, rules-block.md, then this section after a `---` line.
Runtime: OpenCode or Gemini, through `run-card build <id>` (headless) or `run-card go <id>`.
It never stops for an OK: the plan was approved in the planner session. -->

---

# Task (builder): <PREFIX>-<id> — <card title>

Odoo: <task_url>

**Complexity:** <M|L|SDD>. Prompt <NN> of <total>. Runs after the planner session
`<NN>-<id>-<slug>-planner.md`.

## Before anything

1. Read `<batch_dir>\decisions\<id>.md`. If it does not exist, **stop**: the planner has not
   finished. Do not plan on your own. If it exists, it is the plan Camilo approved: rule 2 is
   already satisfied, so do not stop for another OK before coding (this session may be headless).
2. Work on the branch its `Branch:` line names (normally `<PREFIX>-<id>-<slug>`), in every repo
   that line lists. Rule 1 still applies: under run-card you are already on it; otherwise fetch,
   status, and never check out over dirty work.
3. Find the planner's RED commit in each repo (`git log --oneline` for
   `test(...): ... (<PREFIX>-<id>)`), run the RED tests it lists and confirm they fail for the
   reason it records.
4. <For SDD: read `openspec/changes/<change>/tasks.md`; apply tasks in order and tick them.>

## Do

- Follow "Builder steps" in the decision record, in order.
- Make the RED tests GREEN **without editing the files of the RED commit** (rule 3). If a test
  looks wrong, stop and ask Camilo.
- Edge cases you hit get tests in **new** files, committed with the code that makes them pass
  (`feat`/`fix`, not `test(...)`, so the RED commit stays the one run-card finds).
- At least one implementation commit per target repo, after its RED commit.
- Run the repo checks from the context table. For Web UI, run Playwright locally; for Mobile UI
  under `run-card`, leave Simulator E2E to `run-card e2e <id>` (Mac iOS Simulator via `agent-device`)
  so you do not attempt to boot an Android emulator on Windows.
- Commit per slice: `<type>(<scope>): <what> (<PREFIX>-<id>)`. Leave the working trees clean.

## Do not

- Decide anything listed under "Open" in the decision record.
- Change scope. New findings go into the decision record under "Notes for later".

## Done when

- [ ] Every RED test from the planner is GREEN, and `git diff <red-sha>..HEAD -- <red files>` is
      empty in every repo.
- [ ] Repo checks pass (or failures match the clean-branch baseline, shown side by side).
- [ ] E2E evidence recorded when there is UI.
- [ ] Final report delivered (rules block) with the Odoo note.
