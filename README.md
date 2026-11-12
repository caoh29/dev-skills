# dev-skills

Camilo's personal daily-workflow skills for appXcale projects (Reck'N, Mi Nómina, 888buyer).
Plain `SKILL.md` files that run on Claude Code, OpenCode and Gemini.

| Skill | Use it to |
|---|---|
| `plan-week` | propose weekly allocation and Current Sprint cards, move approved cards |
| `plan-day` | recap yesterday, log hours, standup, pick today's cards |
| `task-prompt` | turn Odoo card ids into a batch of session prompts in `opencode-prompts/` |
| `deploy-reckn` | gated Reck'N release (GitHub Actions promotions + EAS) |
| `deploy-888buyer` | gated manual 888buyer release (VM backend, `deploy.sh`, EAS) |

Mi Nómina deploys with its own repo skill (`mi-nomina/.claude/skills/deploy-prod-nomina`).

## Layout

- `_workflow/projects.yaml` — projects, Odoo boards, repos, branches.
- `_workflow/collect_brief.py` — deterministic read-only brief → `state/<project>/brief-DATE.md`.
- `_workflow/sync_state.md`, `knowledge-routing.md`, `odoo-writes.md` — shared protocols.
- `state/<project>/` — sprint, daily and facts files (briefs are gitignored).

Odoo and Fathom access reuse the llm-wiki tools (`tools/odoo-api`, `tools/fathom-api`); set
`LLM_WIKI` if the wiki is not at `C:/Users/crono/GIT/appxcale/llm-wiki`.

## Setup

```powershell
./install.ps1 -WhatIf     # preview junctions
./install.ps1             # link skills into ~/.claude, ~/.config/opencode, ~/.gemini
./install.ps1 -Schedule   # also run the brief on weekdays at 07:00 (opt-in)
```

## Tests

```bash
cd _workflow && uv run --no-project --with pytest --with pyyaml python -m pytest -q tests
```
