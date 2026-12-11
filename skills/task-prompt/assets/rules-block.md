<!-- Rules block: paste after the project context. Keep the wording and numbering identical in every
prompt of a batch; only the card values change. Contract details: references/run-card-contract.md.
Placeholders:
  <PREFIX>              projects.yaml `branch_prefix`. When it is empty (Mi Nómina), drop `<PREFIX>-`
                        everywhere: the branch is `<id>-<slug>` and the card tag is `(<id>)`.
  <id>, <slug>          Odoo id and the slug from the file name `NN-<id>-<slug>[-planner|-builder].md`.
                        The branch must be exactly `<PREFIX>-<id>-<slug>` (run-card derives it from
                        the file name until the decision record exists).
  <target repos>        comma-separated names of the repos in the prompt's Repositories table.
  <target repo shas>    `<repo> <sha>` per target repo, comma-separated, `<sha>` left for the agent,
                        for example `reckn-backend <sha>, customer-expo <sha>`. When the target repos
                        have different integration branches, write `origin/<integration> @ <repo>
                        <sha>` per repo, separated by `; `.
  <integration>, <pr_target>   from projects.yaml (the Repositories table).
  <batch_dir>           the batch folder, Windows path.
  <worktrees_root>      projects.yaml `worktrees_root`, Windows path (run_card.worktree_path is
                        <worktrees_root>/<branch>/<repo>). -->

## Rules

1. **Branch `<PREFIX>-<id>-<slug>` in every target repo (<target repos>).**
   - **Started by run-card?** Then your working directory is already on that branch: a worktree
     under `<worktrees_root>\<PREFIX>-<id>-<slug>\<repo>` (or the repo's main checkout, when it was
     already on that branch), with the other target repos set up the same way next to it. Work
     there. Do not create another branch or worktree, and do not switch branches in any checkout.
   - **Otherwise** work in the main checkout, not a worktree: run `git fetch`, then `git status`.
     If the tree is clean, create `<PREFIX>-<id>-<slug>` from `origin/<integration>`. If it is
     dirty or on someone else's branch, **ask Camilo**. Never discard, reset, stash or check out
     over his work.
   - Check the branch before every commit and push:
     `test "$(git branch --show-current)" = <PREFIX>-<id>-<slug> && git commit ...`.
2. **Plan first, then STOP.** Present the diagnosis, re-checked against `origin/<integration>`,
   and the plan. Wait for Camilo's approval before editing code. Once approved, write the decision
   record to `<batch_dir>\decisions\<id>.md`. It must start with these two lines, unindented and
   exactly in this form, naming only the target repos (run-card parses them):
   ```
   Branch: <PREFIX>-<id>-<slug> (<target repos>)
   Base: origin/<integration> @ <target repo shas>
   ```
   Then the decisions, new modules or endpoints, what is still open, and a `## E2E scenario`
   section with the steps (run-card hands that section to the E2E agent).
3. **Strict TDD, with one RED commit per repo.**
   - Write the failing tests first and run them to show RED.
   - In **each** target repo, commit them as **one** commit whose subject is
     `test(<scope>): <what it pins> (<PREFIX>-<id>)`. That is the RED commit the run-card gate
     looks for; no other commit in this card uses the `test(...)` type with the card tag.
   - Implementation goes in later commits (`feat`/`fix`/`refactor`), at least one per repo.
   - **Never modify the RED test files after the RED commit**: not to make them pass, not to
     weaken an assertion. Tests for edge cases you find later go in **new** files, committed with
     the code that makes them pass. If a RED test looks wrong, stop and ask Camilo.
   - Leave every target repo's working tree clean at the end: the gate fails on uncommitted or
     untracked files.
4. **End-to-end when there is UI.**
   - **Web:** drive the change with Playwright (the `playwright-cli` skill or `npx playwright`)
     against the local app.
   - **Mobile:** runs on the **Mac iOS Simulator (`iPhone 17 Pro`) over SSH via `run-card e2e <id>`
     using `agent-device`** — never write "Android emulator" (this Windows machine has no Android
     SDK/emulator). Use staging QA accounts from `state/<project>/qa-accounts.local.md` (never
     print or hardcode passwords). The Simulator cannot receive real FCM pushes: test push routing
     through the in-app Notifications list and mark real-device checks (push tap, haptics, camera)
     as manual physical-iPhone steps.
   - **Backend-only cards:** write a short API/curl check under `## E2E scenario` (never leave the
     section empty). Attach evidence (screenshots or run log) to the final report.
5. **Commits and PRs.**
   - Conventional commits with the card suffix, for example `fix(reports): ... (<PREFIX>-<id>)`,
     one per slice.
   - **Never add Co-Authored-By or any AI attribution**, in commits or in PRs.
   - After approval, commit and push each slice so Camilo can test across repos.
   - Open a PR to `<pr_target>` **only with Camilo's OK**. One PR per repo; many commits is fine.
6. **Secrets.** Never open, print or commit `.env` files, keys, service-account JSON, store
   credentials or tokens. Never tail or paste raw auth headers or DRF/JWT session tokens from
   Metro or API logs into reports, notes, or transcripts. Check that a variable exists by name only.
7. **Side effects.** Never run migrations or data changes against staging or production. Never
   create real charges, refunds, transfers, payouts, emails or pushes to real users.
8. **Odoo.** Do not touch Odoo. Never call `ask_followers()` or post public `mt_comment` /
   `Discussions` comments that email clients automatically. At the end, give Camilo a short
   English chatter note he can paste on the card. Findings go in the chatter, never in the description.
9. **Ambiguity.** If a business rule is ambiguous, do not invent it. Ask Camilo, who checks with
   the client. Items under "Open" are not decided.
10. **Language.** Code, comments, commits and PR text in English. New UI text goes through the
    app's translation catalogue when it has one (English and neutral Spanish), never hardcoded.
11. **Stay within your card (scope cap).** Work that belongs to another card goes in the decision
    record as a note. If QA or E2E uncovers more than 3 out-of-scope bugs or polish items, record
    them under `FOLLOW-UPS` / `Notes for later` as candidates for new cards instead of expanding
    the current branch. Do not build them here.

## Final report

Give Camilo:
- the diagnosis, with `repo@branch:path:line` references;
- what changed;
- the tests and checks run, with their output (RED then GREEN), and the RED commit SHA per repo;
- e2e evidence when there is UI;
- the branch and PR names;
- anything still open;
- the path of the decision record;
- a `## Odoo note` section with a short English chatter note (parsed automatically by `run-card ship`).
