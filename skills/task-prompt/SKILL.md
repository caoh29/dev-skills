---
name: task-prompt
description: "Trigger: task prompt, session prompt, prompt for card, generar prompt. Turn Odoo card ids into a sized batch of self-contained session prompts in opencode-prompts."
license: Apache-2.0
metadata:
  author: "caoh29"
  version: "1.0"
---

# task-prompt

## Activation Contract

Load when Camilo gives one or more Odoo card ids and wants session prompts for another agent
runtime (OpenCode, Gemini, Claude), or when plan-day chains here.
`DEV_SKILLS` = env `DEV_SKILLS`, else two levels above this file's real path, else
`C:/Users/crono/GIT/dev-skills`. Project, repos, branches and prefix come from
`_workflow/projects.yaml`.

## Hard Rules

1. Read-only everywhere except the new batch folder under `prompts_root`
   (`C:/Users/crono/GIT/appxcale/opencode-prompts`). Never write to Odoo, the wiki or a repo.
2. Every prompt is self-contained: shared context block + rules block + one task, in English.
3. Evidence lines are re-checked on `origin/<integration>` today and cite `repo@branch:path:line`;
   unverified claims are labelled "verify".
4. Never put secrets, `.env` values or test-account passwords in a prompt.
5. Business rules that are not decided go under "Open", never into "Do".

## Decision Gates

| Size | Files | Runtime |
|---|---|---|
| XS / S | `NN-<id>-<slug>.md` (single) | OpenCode Go or Gemini, end to end; it stops for an OK, so under run-card use `run-card go <id>` (interactive build) |
| M / L | `NN-<id>-<slug>-planner.md` + `NN-<id>-<slug>-builder.md` | planner: Claude (plan, RED tests, `decisions/<id>.md`, STOP); builder: OpenCode/Gemini (read the decision, make tests green) |
| SDD | planner + builder | planner: Claude runs the SDD cycle up to tasks + RED tests; builder: apply/verify |

Mi Nómina cards are always SDD (repo `AGENTS.md`). Sizing rules: `references/sizing.md`.

## Execution Steps

1. Resolve the project from the card's Odoo project; confirm against `projects.yaml`.
2. Gather per card (`references/gathering.md`): card + chatter (`read_tasks`, `task_chatter`),
   wiki client pages under `wiki_client_dir`, `state/<p>/facts.md` and Engram `<p>/facts`,
   each repo's guidance files, and the last 10 commits on `origin/<integration>`.
3. Classify XS/S/M/L/SDD with one-line evidence; order the batch least to most complex,
   dependencies first.
4. Show the plan (table below) and STOP for OK before writing files.
5. Write `<prompts_root>/<project>-YYYY-MM-DD[-slug]/`: `README.md` from
   `assets/readme-template.md`, one file per card from `assets/single.md` or
   `assets/planner.md` + `assets/builder.md`, each starting with `assets/context-<project>.md`
   and `assets/rules-block.md`. Create an empty `decisions/`.
   The file name's slug is the branch: `NN-<id>-<slug>` gives `<PREFIX>-<id>-<slug>`, and a
   planner/builder pair shares one slug. Every prompt must satisfy
   `references/run-card-contract.md` as written, with no hand edits.
   If any card has Odoo attachments (images, videos, PDFs), download them into
   `<batch_dir>/assets/<id>/` via `python _workflow/fetch_attachments.py <ids...> --out <batch_dir>/assets`
   and list the local paths in that card's prompt.
6. Record any stale fact found while gathering per `_workflow/knowledge-routing.md`.

## Output Contract

- Plan table: #, file, Odoo link, card, size, runtime.
- After writing: batch folder path, file list, and which cards wait on someone (not prompted or
  marked WAITS ON).

## References

- `references/sizing.md`, `references/gathering.md`, `references/run-card-contract.md`.
- `assets/context-reckn.md`, `assets/context-nomina.md`, `assets/context-buyer.md`,
  `assets/rules-block.md`, `assets/single.md`, `assets/planner.md`, `assets/builder.md`,
  `assets/readme-template.md`.
- `../../_workflow/projects.yaml`, `../../_workflow/knowledge-routing.md`,
  `../../_workflow/run_card.py`.
