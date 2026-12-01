# dev-skills Architecture & Engineering Rules

Personal AI-native workflow skills and Python CLI tools for appXcale projects.
All code, docstrings, comments, tests, commit messages, and docs MUST be in **English**.

## Architecture: Pragmatic Hexagonal + Screaming (`_workflow/`)

`_workflow/` follows a **Functional Core, Imperative Shell** layout organized by capability (Screaming Architecture). Every top-level CLI script stays a thin entrypoint so PowerShell shims (`run-card.ps1`, `discord-bridge.ps1`) and skill commands keep working unchanged.

```text
_workflow/
├── run_card.py              # Thin CLI entrypoint + public facade
├── runcard/                 # Card lifecycle runner
│   ├── constants.py         # Centralized defaults, regexes, timeouts, ports, verdicts, Mac env
│   ├── core/                # Pure logic (NO subprocess, NO network, NO adapters/commands imports)
│   ├── adapters/            # External I/O (git, gh, ssh/Mac, worktrees, runtimes, Discord/notify, Odoo)
│   ├── commands/            # 1 readable file per use case (plan, build, fix, dev, e2e, ios, ship, status, go)
│   └── cli.py               # Argparse setup and command dispatch
├── discord_bridge.py        # Thin CLI entrypoint + public facade
├── bridge/                  # Bi-directional Discord <-> herdr / run-card bridge
│   ├── constants.py         # Allowed commands, timeouts, Discord limits, poll intervals
│   ├── core/                # Pure parsing, access control, formatting, watcher transitions
│   ├── adapters/            # herdr CLI, run-card subprocess, Discord config loader
│   └── app.py               # Command dispatch & Discord client loop
├── collect_brief.py         # Thin CLI entrypoint + public facade
├── brief/                   # Daily/weekly brief collector
│   ├── constants.py         # Stage names, timeouts, paths, markers
│   ├── core/                # Pure filtering, grouping, markdown rendering
│   ├── adapters/            # Git, gh, Odoo, Fathom, Slack readers
│   └── runner.py            # Orchestration & CLI
├── release_check.py         # Standalone Reck'N release preflight
├── test_reckn.py            # Standalone Reck'N Django test runner
├── fetch_attachments.py     # Standalone Odoo attachment downloader
└── tests/                   # Pytest suite (includes test_architecture.py guardrails)
```

## Non-Negotiable Rules

1. **Line-count ceiling:** Target **100–200 lines** per module under `_workflow/{runcard,bridge,brief}/` (hard architectural guard: **<= 220 lines**). When a file grows past ~200 lines, split by responsibility instead of appending.
2. **Dependency direction (Hexagonal):**
   - `core/` is **pure**: MUST NOT import `subprocess`, `urllib`, `discord`, `adapters`, or `commands`.
   - `adapters/` wraps external I/O and may import `constants` and `core`, never `commands`.
   - `commands/` (and `cli.py` / `app.py` / `runner.py`) orchestrates `core` + `adapters` like a short, top-to-bottom recipe.
3. **Centralized constants:** Timeouts, ports, regexes, verdict tokens, Mac SSH env strings, command allowlists, and repeated literals belong in each package's `constants.py` — never scattered as magic strings or numbers.
4. **No over-engineering (Ponytail):** Prefer plain functions and dataclasses over abstract base classes, single-implementation factories, or ceremonial DI containers. Standard library first.
5. **Thin entrypoints:** `_workflow/run_card.py`, `_workflow/discord_bridge.py`, and `_workflow/collect_brief.py` only expose the CLI `main()` and any compatibility re-exports.
6. **Commit discipline:** Conventional commits only (`feat(...)`, `fix(...)`, `refactor(...)`, `docs(...)`, `test(...)`). Never add `Co-Authored-By` or AI attribution. Always update `README.md` when user-facing commands or layout change.
7. **Secrets:** Never commit tokens, passwords, or `state/**/*.local.*` files.
8. **No automatic client emails:** `_workflow/` MUST NEVER call `odoo.ask_followers()` or post public Odoo `mt_comment` / `Discussions` comments (always use internal `post_note()` / `mt_note`). Any client-facing message requires a separate, explicit manual approval from Camilo showing exact recipients and final text.

## Verification Commands

Run from `_workflow/`:

```powershell
uv run --no-project --with pytest --with pyyaml python -m pytest -q tests
```

`tests/test_architecture.py` enforces the module line ceiling and `core/` import purity on every test run.
