# dev-skills

Personal AI-native daily workflow skills and card runner for appXcale projects (**Reck'N**, **Mi Nómina**, **888buyer**).
Plain `SKILL.md` files that run on **Claude Code**, **Antigravity (`agy`)**, and **OpenCode**, paired with a deterministic Python runner (`run-card`) for worktrees, quality gates, local dev stacks, Mac iOS builds, and shipping.

---

## End-to-End Lifecycle (Start to Finish)

```text
Weekly:   plan-week
             ↓
Daily:    plan-day → task-prompt (writes opencode-prompts/<batch>/)
             ↓
Per card: run-card plan <id>         # interactive in isolated worktree → OK plan → RED tests + decisions/<id>.md
             ↓
          run-card build <id>        # unattended → Quality Gate (RED untouched) → push + Draft PR
             ↓
          run-card dev <project>     # Docker + Windows Terminal tabs for backend/web
          run-card ios <id>          # SSH sync + minimal build + pnpm ios on Mac → iPhone 11 QA
             ↓
          [if QA finds issues]
          run-card fix <id> "..."    # iterate in same worktree → auto-push to Draft PR → re-run ios
             ↓
          run-card ship <id>         # CI check gate → single y/N → merge PRs → pull dev → Odoo In Review → Engram → clean
             ↓
Post-merge: smoke-check `dev` (on complex cards, verify integration with teammates' recent merges)
             ↓
Release:  Staging (typically Thursday night before Friday client demos)
          Production (biweekly / monthly / on client request) → manual QA
```

---

## 1. Skills Reference

| Skill | When to run | What it does |
|---|---|---|
| `plan-week` | Sunday night / Monday morning | Proposes weekly % allocation and `Current Sprint` cards, moves approved cards in Odoo |
| `plan-day` | Start of each workday | Recap yesterday, log hours (`log-time`), draft standup (`daily.py`), pick 1–4 cards, chain `task-prompt` |
| `task-prompt` | After picking today's cards | Turns Odoo card IDs into a session prompt batch in `opencode-prompts/<project>-YYYY-MM-DD[-slug]/` |
| `debug-reckn` | Prod incident on Reck'N | Read-only prod investigation by default (`guard.py` blocks writes unless explicit 60-min `"fix mode"`) |
| `deploy-reckn` | Thursday night staging / prod | Gated Reck'N release (GitHub Actions `dev → staging → main` promotions + EAS) |
| `deploy-888buyer` | Staging / prod release | Gated manual 888buyer release (SQLite backup, `prisma:migrate:prod`, PM2, `deploy.sh`, EAS) |

Mi Nómina deploys with its own repo skill (`mi-nomina/.claude/skills/deploy-prod-nomina`).

---

## 2. `run-card` Playbook (Card Execution)

Run `./install.ps1` once to install the global `run-card` shim into `~/.local/bin` — then run `run-card ...` from **any directory** (PowerShell, `herdr`, CMD). You can also run `.\run-card.ps1 ...` directly from `C:\Users\crono\GIT\dev-skills`. Every subcommand supports `--dry-run`.

### One-Command Orchestrator (`go`) & Automated Mobile E2E (`e2e`)
Drive an entire card from its Odoo ID (auto-runs `task-prompt` if missing → interactive `plan` → `build` + Quality Gate + Draft PR → optional Mac iOS Simulator E2E via `agent-device`):

```powershell
# Full flow from Odoo ID (only pauses for your plan approval + build confirmation)
run-card go 3746 --plan-runtime claude-max --build-runtime agy --with-e2e

# Automated Round-1 mobile E2E on Mac iOS Simulator (reads `## E2E scenario` from decisions/<id>.md)
run-card e2e 3746                                 # boot iPhone 16 Pro Sim, build branch, drive with agent-device
run-card e2e 3746 --skip-build                    # app already running on Simulator; run agent-device QA only
run-card e2e 3746 --device "iPhone 15 Pro"        # pick another Simulator
```

### Step A — Plan (interactive, protects product quality)
Creates isolated git worktrees under `C:\Users\crono\GIT\appxcale\.worktrees\<branch>\<repo>` (copying `.env` and junction-linking `env`/`venv` so your main checkouts stay clean on `dev`/`main`/`stable`), then opens the native runtime with the planner prompt:

```powershell
.\run-card.ps1 plan 3742                       # defaults to claude-max
.\run-card.ps1 plan 3742 --runtime claude-pro  # personal Claude Pro (~/.claude-personal)
.\run-card.ps1 plan 3742 --runtime agy         # Antigravity interactive
.\run-card.ps1 plan 3742 --herdr               # launch inside herdr
```

**Done when:** you approve the plan, the planner commits failing RED tests, and writes `decisions/<id>.md`.

### Step B — Build (unattended + Quality Gate + Draft PR)
Runs the builder prompt in the same worktree, enforces the **mechanical Quality Gate** (working tree clean, new commits after RED, **RED test files untouched**), writes `<batch>/reports/<id>.md`, pushes the branch, and opens **Draft PR(s)** so GitHub `pr-checks` start immediately:

```powershell
.\run-card.ps1 build 3742                                                    # defaults to agy headless
.\run-card.ps1 build 3742 --runtime claude-max --model sonnet --effort medium # Claude Max with Sonnet
.\run-card.ps1 build 3742 --runtime claude-pro --model sonnet --effort low    # personal Claude Pro
.\run-card.ps1 build 3742 --runtime agy --effort high                         # Antigravity with custom effort
.\run-card.ps1 build 3742 --runtime opencode --model provider/model#variant   # OpenCode headless
.\run-card.ps1 build 3742 --interactive                                       # watch/steer live instead of headless
.\run-card.ps1 build 3742 --no-pr                                             # stop after local Quality Gate without pushing
.\run-card.ps1 check 3742                                                     # re-run Quality Gate read-only anytime
.\run-card.ps1 pr 3742                                                        # push branch(es) & open Draft PR(s) without re-running builder
.\run-card.ps1 status                                                         # live table of active worktrees, PRs, and CI checks
.\run-card.ps1 status --no-pr                                                 # fast local-only worktree status
```

`--model` and `--effort` (`low|medium|high|xhigh|max`, for `claude`/`agy`; OpenCode uses `provider/model#variant` in `--model`) work on `plan`, `build`, and `fix`.

**Quota rotation:** if a subscription runs out mid-build, re-run `build` with another `--runtime`. It detects existing WIP/commits and resumes from `decisions/<id>.md` + `git status`.

### Step C — Local Backend & Mac iOS QA
Start only the local services you need in Windows Terminal (`wt`):

```powershell
# Reck'N (default = backend only: docker compose + api + worker + beat; no dashboard)
.\run-card.ps1 dev reckn
.\run-card.ps1 dev reckn --migrate              # run manage.py migrate before runserver
.\run-card.ps1 dev reckn --only api             # only Django runserver
.\run-card.ps1 dev reckn --only api,dashboard   # API + dashboard
.\run-card.ps1 dev reckn --only all             # api + worker + beat + dashboard
.\run-card.ps1 dev reckn --card 3742            # run from card worktree when present

# Mi Nómina (default = backend + frontend)
.\run-card.ps1 dev nomina
.\run-card.ps1 dev nomina --only backend --migrate

# 888buyer (default = backend + web; Express 5 + SQLite, no Docker)
.\run-card.ps1 dev buyer
.\run-card.ps1 dev buyer --only backend
```

Sync and run iOS on the Mac Mini (`appxcaleair@192.168.40.13`) in dedicated Windows Terminal tab(s):

```powershell
.\run-card.ps1 ios 3742                                   # infers mobile repo(s), opens tab(s)
.\run-card.ps1 ios 3742 --repo customer-expo              # specific mobile repo
.\run-card.ps1 ios 3750 --repo customer-expo,reckn-host-app  # two tabs in one command
.\run-card.ps1 ios 3742 --no-launch                       # sync + install/prebuild only (if using Warp)
.\run-card.ps1 ios 3742 --force-native                    # force pnpm install && pnpm prebuild
.\run-card.ps1 ios 3742 --inline                          # run in current terminal instead of new tab
```

How `ios` chooses what to run based on `git diff`:
- **JS/TS only (`reload`)**: skips `install`/`prebuild`, unlocks macOS keychain if needed, launches `pnpm ios`.
- **`package.json` / `pnpm-lock.yaml` (`install`)**: runs `pnpm install`, then `pnpm ios`.
- **`app.json` / `app.config.*` / `plugins/` / `ios/` (`native`)**: runs `pnpm install && pnpm prebuild`, then `pnpm ios`.

### Step D — Iterate on QA Feedback (`fix`)
If testing on the iPhone reveals issues, iterate directly on the same worktree/branch and push to the same Draft PR:

```powershell
# Headless fix + auto-push to Draft PR branch
.\run-card.ps1 fix 3742 "Fix tile spacing on iPhone 11 and handle empty specialty list"

# Interactive session in the card worktree for multi-turn debugging
.\run-card.ps1 fix 3742 --runtime claude-max --herdr
```

Then re-run `.\run-card.ps1 ios 3742` to verify on the iPhone.

### Step E — Ship & Clean Up (`ship` / `clean`)
When QA passes, close the entire card behind **one single `[y/N]` confirmation**:

```powershell
.\run-card.ps1 ship 3742 --dry-run             # preview PR checks, Odoo note, stage, Engram, clean
.\run-card.ps1 ship 3742                       # full close-out with y/N gate
.\run-card.ps1 ship 3742 --note "Custom note"  # override auto-extracted Odoo chatter note
.\run-card.ps1 ship 3742 --keep-worktrees      # keep worktrees if you still want them
```

What `ship` does after you confirm `y`:
1. Verifies GitHub `pr-checks` across every repo of the card (blocks if `FAIL` or `PENDING`, unless `--skip-checks`).
2. Marks Draft PRs ready (`gh pr ready`), merges with `--merge`, and pulls `dev`/`main`/`stable` in each local checkout.
3. Posts the chatter note (`mt_note`, never touches `description`) and moves the Odoo card to `In Review` via `llm-wiki/tools/odoo-api/odoo.py`, with read-back.
4. Saves a shipped decision in Engram.
5. Removes the card's worktrees and runs `git worktree prune` (or run `.\run-card.ps1 clean 3742` manually anytime).

### Step F — Post-Merge Sanity Check & Releases
- **Post-merge on `dev`:** for complex or multi-repo cards, do a quick smoke check on the merged `dev` branch to make sure nothing conflicts with recent teammate merges.
- **Release preflight (`release-check`):** run `.\run-card.ps1 release-check --target staging` (Thursday night) or `--target prod` to get a read-only table of commits ahead, `RECKN-<id>` cards, pending Django migrations, new env var names, mobile native/config triggers (with EAS hints), and open PRs still targeting `dev`.
- **Staging deploy (usually Thursday night):** promote `dev → staging` using `deploy-reckn` / `deploy-888buyer` / `/deploy-prod-nomina` so client demos are ready for Friday.
- **Production deploy (biweekly / monthly / on request):** gated release with explicit `YES`, followed by manual QA in production.

---

## 3. Runtimes & Configuration

Configured in `_workflow/projects.yaml`:
- `runtimes`: `claude-max` (company default), `claude-pro` (`CLAUDE_CONFIG_DIR=~/.claude-personal`), `agy` (Google Antigravity), `opencode`.
- `mac_builder`: `appxcaleair@192.168.40.13` with `customer-expo`, `reckn-host-app`, `888buyer-frontend`.
  - If the Mac's LAN IP changes via DHCP, update `mac_builder.host` in `_workflow/projects.yaml` (or pass `--host <ip>`).
  - `run-card ios` automatically injects `/opt/homebrew/bin` into `PATH`, sets `LANG=en_US.UTF-8`, rewrites GitHub HTTPS → SSH for `fetch`/`pull` (avoids macOS Keychain `-25308`), and unlocks `login.keychain-db` interactively if locked (avoids `codesign errSecInternalComponent`).

---

## 4. Layout

- `_workflow/projects.yaml` — projects, Odoo boards, repos, branches, runtimes, Mac builder.
- `_workflow/collect_brief.py` — deterministic read-only brief → `state/<project>/brief-DATE.md`.
- `_workflow/run_card.py` + `run-card.ps1` — card lifecycle runner (`plan`, `build`, `fix`, `check`, `dev`, `ios`, `ship`, `clean`).
- `_workflow/test_reckn.py` — deterministic `reckn-backend` test wrapper (verifies Redis, prevents concurrent DB collisions, orders `TransactionTestCase` suites last).
- `_workflow/fetch_attachments.py` — downloads Odoo task attachments into `<batch>/assets/<id>/`.
- `_workflow/sync_state.md`, `knowledge-routing.md`, `odoo-writes.md` — shared protocols.
- `state/<project>/` — sprint, daily, ops-log, and facts files (briefs are gitignored).
- `docs/guia-de-trabajo.html` — visual Spanish workflow reference.

Odoo and Fathom access reuse the llm-wiki tools (`tools/odoo-api`, `tools/fathom-api`); set `LLM_WIKI` if the wiki is not at `C:/Users/crono/GIT/appxcale/llm-wiki`.

---

## 5. Setup & Tests

```powershell
./install.ps1 -WhatIf     # preview skill junctions + global run-card shim
./install.ps1             # link skills into ~/.claude, ~/.config/opencode, ~/.gemini + install ~/.local/bin/run-card.cmd
./install.ps1 -Schedule   # also run collect_brief.py on weekdays at 07:00 (opt-in)
```

```powershell
cd _workflow
uv run --no-project --with pytest --with pyyaml python -m pytest -q tests
```
