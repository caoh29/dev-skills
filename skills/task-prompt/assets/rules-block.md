<!-- Rules block: paste after the project context. Replace <PREFIX>, <integration>, <pr_target>,
<batch_dir>. Keep the numbering; prompts in a batch must share identical rules. -->

## Rules

1. **Branch in the main checkout, not a worktree.**
   - Run `git fetch` first, then `git status`.
   - If the tree is clean, create `<PREFIX>-<odoo-id>-<slug>` from `origin/<integration>`.
   - If it is dirty or on someone else's branch, **ask Camilo**. Never discard, reset, stash or
     check out over his work.
   - Check the branch before every commit and push:
     `test "$(git branch --show-current)" = <PREFIX>-<id>-<slug> && git commit ...`.
2. **Plan first, then STOP.** Present the diagnosis, re-checked against `origin/<integration>`,
   and the plan. Wait for Camilo's approval before editing code. Once approved, write the decision
   record to `<batch_dir>\decisions\<odoo-id>.md`: the decisions, new modules or endpoints, and
   what is still open.
3. **Strict TDD.** Write the failing test first, show it RED, then make it GREEN. Never edit a
   failing test to make it pass. Never weaken an assertion.
4. **End-to-end when there is UI.** Web: drive the change with Playwright (the `playwright-cli`
   skill or `npx playwright`) against the local app. Mobile: drive it with `agent-device` on a
   simulator or emulator. Attach the evidence (screenshots or the run log) to the final report.
5. **Commits and PRs.**
   - Conventional commits with the card suffix, for example `fix(reports): ... (<PREFIX>-1234)`,
     one per slice.
   - **Never add Co-Authored-By or any AI attribution**, in commits or in PRs.
   - After approval, commit and push each slice so Camilo can test across repos.
   - Open a PR to `<pr_target>` **only with Camilo's OK**. One PR per repo; many commits is fine.
6. **Secrets.** Never open, print or commit `.env` files, keys, service-account JSON, store
   credentials or tokens. Check that a variable exists by name only.
7. **Side effects.** Never run migrations or data changes against staging or production. Never
   create real charges, refunds, transfers, payouts, emails or pushes to real users.
8. **Odoo.** Do not touch Odoo. At the end, give Camilo a short English chatter note he can paste
   on the card. Findings go in the chatter, never in the description.
9. **Ambiguity.** If a business rule is ambiguous, do not invent it. Ask Camilo, who checks with
   the client. Items under "Open" are not decided.
10. **Language.** Code, comments, commits and PR text in English. New UI text goes through the
    app's translation catalogue when it has one (English and neutral Spanish), never hardcoded.
11. **Stay within your card.** Work that belongs to another card goes in the decision record as a
    note. Do not build it.

## Final report

Give Camilo:
- the diagnosis, with `repo@branch:path:line` references;
- what changed;
- the tests and checks run, with their output (RED then GREEN);
- e2e evidence when there is UI;
- the branch and PR names;
- anything still open;
- the path of the decision record;
- the Odoo note.
