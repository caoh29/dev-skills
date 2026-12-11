# dev-skills

Personal AI-native daily workflow skills and card runner for appXcale projects (**Reck'N**, **Mi Nómina**, **888buyer**).
Plain `SKILL.md` files that run on **Claude Code**, **Antigravity (`agy`)**, and **OpenCode**, paired with deterministic Python tools (`run-card`, `test_reckn.py`, `release_check.py`, `fetch_attachments.py`) for worktrees, quality gates, local dev stacks, Mac iOS Simulator E2E (`agent-device`), physical iPhone builds, and shipping.

---

## End-to-End Lifecycle (Start to Finish)

```text
Weekly:     plan-week
               ↓
Daily:      plan-day → task-prompt (writes opencode-prompts/<batch>/ + downloads Odoo assets/)
               ↓
Per card:   run-card go <id> --with-e2e      # OR step-by-step below:
              1. run-card plan <id>          # interactive in isolated worktree → OK plan → RED tests + decisions/<id>.md
              2. run-card build <id>         # headless (or --interactive) → Quality Gate → push + Draft PR
                 (if you iterated interactively without exiting, run `run-card pr <id>` to push + open PRs)
              3. run-card dev <project>      # Docker + Windows Terminal tabs for local backend/web
                 run-card e2e <id>           # Round-1 automated QA on Mac iOS Simulator via agent-device
                 run-card ios <id>           # optional physical iPhone 11 QA on Mac (dedicated WT tab per app)
              4. [if QA finds issues]
                 run-card fix <id> "..."     # iterate in same worktree → auto-push to Draft PR → re-run e2e/ios
              5. run-card ship <id>          # CI check gate → single y/N → merge PRs → pull dev → Odoo In Review → Engram → clean
               ↓
Post-merge: smoke-check `dev` (on complex cards, verify integration with teammates' recent merges)
               ↓
Demo prep:  run-card demo-pack --open                 # Thursday 15-min dry-run script + HTML E2E screenshot gallery by role
               ↓
Release:    run-card release-check --target staging   # Thursday night preflight (commits, migrations, env vars, mobile impact)
            deploy-reckn / deploy-888buyer / deploy-prod-nomina
            Production (biweekly / monthly / on client request) → manual QA
```

---

## 1. Quick Command Cheat Sheet

After running `./install.ps1` once, `run-card` is installed globally at `~/.local/bin/run-card.cmd` and works from **any folder** (PowerShell, `herdr`, CMD). Every subcommand supports `--dry-run`.

| Command | Purpose |
|---|---|
| `run-card go <id>` | Full orchestrator from Odoo ID: `(task-prompt)` → `plan` → `build` → Draft PR (`--with-e2e` adds Mac Simulator E2E) |
| `run-card plan <id>` | Create/reuse isolated worktree(s) (with `.env` + `env`/`venv` junction) and open interactive planner |
| `run-card build <id>` | Run builder (live-streamed headless or `--interactive`), enforce RED-test Quality Gate, write report, open Draft PR(s) |
| `run-card check <id>` | Re-run the Quality Gate read-only (clean tree, commits after RED, RED test files untouched) |
| `run-card pr <id>` | Push existing local branch(es) and open Draft PR(s) without re-running the builder |
| `run-card dev <project>` | Start Docker + labeled Windows Terminal tabs with Django venv + `:8000` port pre-flight (`--only`, `--migrate`, `--card`, `--port`, `--kill-port`) |
| `run-card e2e <id>` | Automated Round-1 mobile QA: clean-resets Mac mirror, syncs Windows LAN IP to `.env`, boots Simulator, runs per-app Metro (`8081`/`8082`/`8083`), drives `agent-device` |
| `run-card ios <id>` | Sync branch on Mac Mini over SSH, run minimal `reload`/`install`/`native` step, launch `pnpm ios` in dedicated WT tab(s) |
| `run-card fix <id> [msg]` | Iterate on QA feedback in the same worktree (headless + auto-push, or interactive if no message) |
| `run-card ship <id>` | Verify PR CI checks + multi-repo PR completeness (`--allow-partial`), single `[y/N]` gate → merge PRs → pull `dev` → Odoo `In Review` → Engram → `clean` |
| `run-card status` | Live Markdown table of all active `.worktrees/`, commits ahead, PR state, and CI checks (`--no-pr` for instant local) |
| `run-card demo-pack` | Weekly Friday demo script (`MD` + interactive `HTML` gallery with key E2E screenshots & recorded videos grouped by role, `--open`) |
| `run-card demo-e2e` | Video-recorded E2E demo & regression suites on `dev` (`--list`, `--suite`, `--track`, `--all`, `--gaps`, `--skip-build`, `--open`) |
| `run-card release-check` | Read-only Reck'N preflight (`--target staging\|prod`): commits, cards, Django migrations, new env var names, mobile impact, open PRs |
| `run-card clean [<id> \| --merged]` | Remove card worktree(s) or sweep merged/orphaned worktrees safely (unlinks NTFS junctions first, handles long Windows paths via `\\?\`) and prune Git |

---

## 2. Skills Reference

| Skill | When to run | What it does |
|---|---|---|
| `plan-week` | Sunday night / Monday morning | Proposes weekly % allocation and `Current Sprint` cards, moves approved cards in Odoo |
| `plan-day` | Start of each workday | Recap yesterday, log hours (`log-time`), draft standup (`daily.py`), pick 1–4 cards, chain `task-prompt` |
| `task-prompt` | After picking today's cards | Turns Odoo card IDs into a session prompt batch in `opencode-prompts/<project>-YYYY-MM-DD[-slug]/` and downloads Odoo attachments into `assets/` |
| `debug-reckn` | Prod incident on Reck'N | Read-only prod investigation by default (`guard.py` blocks writes unless explicit 60-min `"fix mode"`) |
| `deploy-reckn` | Thursday night staging / prod | Gated Reck'N release (Gate 1 uses `release_check.py`; backend & dashboard via GitHub Actions promotions; mobile via EAS) |
| `deploy-888buyer` | Staging / prod release | Gated manual 888buyer release (SQLite backup, `prisma:migrate:prod`, PM2, `deploy.sh`, EAS) |

Mi Nómina deploys with its own repo skill (`mi-nomina/.claude/skills/deploy-prod-nomina`).

---

## 3. `run-card` Playbook (Detailed)

### One-Command Flow (`go`) — Single Terminal End-to-End
Runs every phase sequentially inside **one terminal** (each phase gets a fresh context window so tokens stay low, while you pick runtime/model/effort per phase and stay in interactive TUI by default; pass `--headless` for unattended build/E2E):

```powershell
# Full interactive lifecycle from Odoo ID (plan -> build -> e2e -> [f] fix / [e] e2e / [i] ios / [p] PR / [s] ship -> dev smoke)
run-card go 3747 --with-e2e

# Pick runtime, model, and effort per phase
run-card go 3747 --plan-runtime claude-max --plan-model opus --plan-effort high `
  --build-runtime claude-max --build-model sonnet --build-effort medium `
  --e2e-runtime claude-max --e2e-model sonnet --e2e-effort medium --with-e2e

# Unattended build & E2E (no TUI)
run-card go 3747 --headless --auto --with-e2e
```

Auto-adapts to the card: skips `plan` on single-prompt (XS/S) cards, skips `plan` if `decisions/<id>.md` already exists, runs `e2e` across every mobile repo the card touches (or skips E2E if backend/web only), and finishes with an optional post-merge smoke check on `dev`.

### Step A — Plan (interactive, protects product quality)
Worktrees live at `C:\Users\crono\GIT\appxcale\.worktrees\<branch>\<repo>` so your main checkouts stay clean on `dev`/`main`/`stable` and Engram still resolves the real repo name from `cwd`.

```powershell
run-card plan 3746                                         # defaults to claude-max
run-card plan 3746 --runtime claude-max --model opus --effort high
run-card plan 3746 --runtime claude-pro                    # personal Claude Pro (~/.claude-personal)
run-card plan 3746 --runtime agy --effort high             # Antigravity interactive
run-card plan 3746 --herdr                                 # launch inside herdr
```

**Done when:** you approve the plan, the planner commits failing RED tests, and writes `decisions/<id>.md` (including `## E2E scenario` for mobile cards).

### Step B — Build (unattended or TUI + Quality Gate + Draft PR)
Runs the builder in the same worktree, enforces the **mechanical Quality Gate** (clean tree, commits after RED, **RED test files untouched**), writes `<batch>/reports/<id>.md`, pushes the branch, and opens **Draft PR(s)**:

```powershell
run-card build 3746                                                    # defaults to agy headless (live streaming)
run-card build 3746 --runtime claude-max --model sonnet --effort medium
run-card build 3746 --runtime claude-max --model opus --effort medium --interactive
run-card build 3746 --runtime claude-pro --model sonnet --effort low   # quota fallback: auto-resumes on same worktree
run-card build 3746 --runtime opencode --model provider/model#variant
run-card build 3746 --no-pr                                            # stop after local Quality Gate
run-card pr 3746                                                       # push branch & open Draft PR(s) manually
run-card check 3746                                                    # re-run Quality Gate read-only
run-card status                                                        # live table of active worktrees & PRs
```

`--model` and `--effort` (`low|medium|high|xhigh|max` for `claude`/`agy`; OpenCode uses `provider/model#variant` in `--model`) work on `plan`, `build`, `fix`, and `e2e`.

**Quota rotation:** if a subscription hits its limit mid-build, re-run `build` with another `--runtime`. It detects existing WIP/commits and injects a resume note so the new harness continues from `decisions/<id>.md` + `git status`.

### Step C — Local Backend, Automated Simulator E2E & Physical iPhone QA
Start only the local services you need in Windows Terminal (`wt`). Before opening tabs (skipped on `--dry-run`), `dev` runs two fast pre-flight checks: verifies the Django venv can `import django` (fails fast with the exact `pip install --no-deps -r requirements.txt` repair command if empty/broken) and checks TCP port occupancy on `:8000` (or `--port P`) so a stale `runserver` never silently shadows the active card branch:

```powershell
# Reck'N (default = backend only: docker compose + api + worker + beat; no dashboard)
run-card dev reckn
run-card dev reckn --migrate              # run manage.py migrate before runserver
run-card dev reckn --only api             # only Django runserver
run-card dev reckn --only api,dashboard   # API + dashboard
run-card dev reckn --only all             # api + worker + beat + dashboard
run-card dev reckn --card 3746            # run from card worktree when present
run-card dev reckn --card 3746 --kill-port  # terminate any stale process on :8000 before starting
run-card dev reckn --card 3746 --port 8001  # run a second backend on an alternate port

# Mi Nómina (default = backend + frontend)
run-card dev nomina
run-card dev nomina --only backend --migrate

# 888buyer (default = backend + web; Express 5 + SQLite, no Docker)
run-card dev buyer
run-card dev buyer --only backend
```

Run automated Round-1 mobile QA on the **Mac iOS Simulator** via `agent-device`. Before launching the agent, `e2e` cleanly resets the Mac mirror to `origin/<branch>` (never fails on dirty remote checkouts), auto-detects your Windows LAN IP and updates any `http://192.168.x.x:` / `http://10.x.x.x:` URL in the Mac repo's `.env`, and isolates Metro onto a fixed per-app port (`customer-expo: 8081`, `reckn-host-app: 8082`, `888buyer-frontend: 8083`) so apps never collide or kill each other's bundler during self-heal. It writes the full prompt to `<batch>/reports/<id>-e2e-prompt.md`, mounts local worktrees + backend repo via `--add-dir`, allows disposable `qa-e2e-<id>-*` dev/staging fixtures, enforces per-step screenshots + a structured `## Post-E2E Review` (`Suggested Follow-ups` for manual approval & `Leftover QA Data`) in `<batch>/reports/<id>-e2e.md`, updates `<batch>/reports/<id>-notes.md`, and saves reusable QA mappings in `state/<project>/qa-accounts.local.md`:

```powershell
run-card e2e 3746                           # boot iPhone 17 Pro Sim, build branch, drive with agent-device
run-card e2e 3746 --max-heal 2              # convergent self-healing loop (PASS / FAIL_PRODUCT -> fix -> retry / FAIL_ENV -> restart Metro / BLOCKED -> escalate)
run-card e2e 3746 --skip-build              # app already running on Simulator; run agent-device QA only
run-card e2e 3746 --device "iPhone 15 Pro"  # pick another Simulator
```

Sync and run on your **physical iPhone 11** via the Mac Mini (`appxcaleair@192.168.40.13`) in dedicated Windows Terminal tab(s):

```powershell
run-card ios 3746                                   # infers mobile repo(s), opens tab(s)
run-card ios 3746 --repo customer-expo              # specific mobile repo
run-card ios 3750 --repo customer-expo,reckn-host-app  # two tabs in one command
run-card ios 3746 --no-launch                       # sync + install/prebuild only (if using Warp)
run-card ios 3746 --force-native                    # force pnpm install && pnpm prebuild
run-card ios 3746 --inline                          # run in current terminal instead of new tab
```

How `ios` chooses what to run based on `git diff`:
- **JS/TS only (`reload`)**: skips `install`/`prebuild`, unlocks macOS Keychain if needed, launches `pnpm ios`.
- **`package.json` / `pnpm-lock.yaml` (`install`)**: runs `pnpm install`, then `pnpm ios`.
- **`app.json` / `app.config.*` / `plugins/` / `ios/` (`native`)**: runs `pnpm install && pnpm prebuild`, then `pnpm ios`.

### Step D — Iterate on QA Feedback (`fix`)
```powershell
# Headless fix + auto-push to Draft PR branch
run-card fix 3746 "Fix tile spacing on iPhone 11 and handle empty specialty list"

# Interactive session in the card worktree for multi-turn debugging
run-card fix 3746 --runtime claude-max --herdr
```

Then re-run `run-card e2e 3746` or `run-card ios 3746` to verify.

### Step E — Ship & Clean Up (`ship` / `clean`)
Closes the entire card behind **one single `[y/N]` confirmation**. Blocks if 0 PRs exist, if any PR check is `FAIL`/`PENDING`, or if a **multi-repo card** is missing a PR on one or more expected target repos (pass `--allow-partial` only when intentionally shipping a subset):

```powershell
run-card ship 3746 --dry-run             # preview PR checks, Odoo note, stage, Engram, clean
run-card ship 3746                       # full close-out with y/N gate
run-card ship 3746 --allow-partial       # override multi-repo missing-PR guard when intentional
run-card ship 3746 --note "Custom note"  # override auto-extracted Odoo chatter note
run-card ship 3746 --keep-worktrees      # keep worktrees if you still want them

# Safe junction-aware worktree cleanup (unlinks NTFS junctions first + handles Windows \\?\ long paths)
run-card clean 3746                      # remove a single card's worktrees
run-card clean --merged --dry-run        # preview merged worktrees + orphaned dirs (skips dirty trees)
run-card clean --merged                  # sweep merged worktrees + orphaned dirs safely
run-card clean --merged --force          # also remove dirty merged worktrees
```

What `ship` does after you confirm `y`:
1. Verifies GitHub `pr-checks` and multi-repo PR completeness across every target repo of the card (blocks on `FAIL`/`PENDING` unless `--skip-checks`, and blocks on missing repo PRs in multi-repo cards unless `--allow-partial`).
2. Marks Draft PRs ready (`gh pr ready`), merges with `--merge`, and pulls `dev`/`main`/`stable` in each local checkout.
3. Posts the chatter note (`mt_note`, never touches `description`) and moves the Odoo card to `In Review` via `llm-wiki/tools/odoo-api/odoo.py`, with read-back.
4. Saves a shipped decision in Engram.
5. Removes the card's worktrees safely (unlinks `node_modules` / `env` / `venv` NTFS junctions before removal so main checkout packages are never touched, falls back to `cmd /c rd /s /q "\\?\<abs>"` for deep Windows paths, prunes Git, and deletes empty `<branch>` folders).

### Step F — Weekly Demo Prep, Sanity Check & Releases
- **Weekly Friday demo pack (`demo-pack`):** run on Thursday afternoon to review everything you shipped this week in one 15-minute dry-run grouped by user role (Entertainer / Organizer / Host / Dashboard / Customer), with clickable E2E screenshots, embedded demo E2E videos, caveats, and a warning list of any cards with 0 E2E shots:
  ```powershell
  run-card demo-pack --open                            # last 7 days for reckn -> state/reckn/demo-YYYY-MM-DD.{md,html} and open in browser
  run-card demo-pack --since 2026-12-04 --open         # custom start date
  run-card demo-pack --project nomina --open           # Mi Nómina weekly demo pack
  run-card demo-pack --all-authors --max-shots 6       # include teammates' merged PRs & up to 6 screenshots/card
  ```
- **Video-recorded Demo & Regression E2E on `dev` (`demo-e2e`):** runs declarative suites under `_workflow/suites/<project>/*.yaml` on the Mac iOS Simulator (1 fresh agent session per track), records `.mp4` videos via `agent-device record`, saves a summary in `state/<project>/demo-YYYY-MM-DD-e2e.md`, and refreshes `demo-YYYY-MM-DD.html` with embedded `<video>` players:
  ```powershell
  run-card demo-e2e --list                             # list all suites & tracks (pos, events, modes, host, i18n)
  run-card demo-e2e --suite pos --open                 # run POS suite on dev and open refreshed demo HTML
  run-card demo-e2e --suite events --skip-build --open # run Events suite reusing already-built Simulator app
  run-card demo-e2e --suite modes --skip-build         # run Entertainer/ESP/Payouts tracks (add --include-opt-in for Brand smoke)
  run-card demo-e2e --gaps --skip-build --open         # record videos for weekly demo-pack cards that had 0 E2E shots
  run-card demo-e2e --all --open                       # run all non-opt-in suites on dev end-to-end
  ```
- **Post-merge on `dev`:** for complex or multi-repo cards, do a quick smoke check on merged `dev` to verify integration with teammates' recent merges.
- **Release preflight (`release-check`):**
  ```powershell
  run-card release-check --target staging            # Thursday night preflight
  run-card release-check --target prod               # production release preflight
  run-card release-check --target staging --no-fetch # instant using local refs
  ```
- **Staging deploy (usually Thursday night):** promote `dev → staging` via `deploy-reckn` / `deploy-888buyer` / `/deploy-prod-nomina` so Friday client demos are ready.
  - `reckn-backend` & `dashboard`: `dev → staging → main` (GitHub Actions deploys automatically on merge).
  - `customer-expo` & `reckn-host-app`: `dev → main` (staging TestFlight builds from `dev`; production merges `dev → main`, checks `app.config.*` + `eas.json`, runs `pnpm prebuild` → `eas build` → `eas submit`; `reckn-host-app` uses `EXPO_NO_CAPABILITIES_SYNC=1`).
- **Production deploy (biweekly / monthly / on request):** gated release with explicit `YES`, followed by manual QA in production.

---

## 4. Standalone Helper Scripts

- **Deterministic `reckn-backend` test runner (`_workflow/test_reckn.py`):**
  ```powershell
  python _workflow/test_reckn.py apps.marketplace apps.orders
  python _workflow/test_reckn.py --card 3746 apps.marketplace
  ```
  Checks Redis on `127.0.0.1:6379` (auto-starts `docker compose up -d` if down), acquires a per-`TEST_DATABASE_NAME` lock to prevent concurrent DB collisions, and runs `TransactionTestCase` suites last so seeds are never flushed mid-run.
- **Odoo task attachment downloader (`_workflow/fetch_attachments.py`):**
  ```powershell
  python _workflow/fetch_attachments.py 3741 3742 --out C:/Users/crono/GIT/appxcale/opencode-prompts/<batch>/assets
  ```
  Downloads images/videos/PDFs attached to Odoo tasks into `<out>/<card_id>/` (idempotent cache + 50 MB size guard).

---

## 5. Runtimes & Mac Configuration

Configured in `_workflow/projects.yaml`:
- **`runtimes`:** `claude-max` (company default), `claude-pro` (`CLAUDE_CONFIG_DIR=~/.claude-personal`), `agy` (Google Antigravity), `opencode`.
- **`mac_builder`:** `appxcaleair@192.168.40.13` with `customer-expo` (Metro `:8081`), `reckn-host-app` (Metro `:8082`), `888buyer-frontend` (Metro `:8083`) and `agent-device` installed globally.
  - If the Mac's LAN IP changes via DHCP (or if you switch to a **Tailscale** IP for remote work), update `mac_builder.host` in `_workflow/projects.yaml` (or pass `--host <ip>`).
  - `run-card ios` & `e2e` automatically inject `/opt/homebrew/bin` into `PATH`, set `LANG=en_US.UTF-8`, rewrite GitHub HTTPS → SSH for `fetch`/`pull` (avoids macOS Keychain `-25308`), and unlock `login.keychain-db` interactively before `pnpm ios` (avoids `codesign errSecInternalComponent`). `e2e` also auto-syncs your Windows LAN IP into the remote repo's `.env` and clean-resets to `origin/<branch>`.
- **Parallelism, push notifications & Discord Bot (`discord-bridge.ps1`):**
  - `run-card e2e` acquires a per-Simulator lock (`%TEMP%/run-card-sim-<device>.lock`) so parallel cards targeting the same Simulator queue cleanly, or pass `--device "iPhone 15 Pro"` to run two Simulators concurrently.
  - `run-card dev reckn --card <id> --port 8001` runs a second local Django backend on a custom port.
  - **One Discord Bot, one channel per project** (`state/discord.local.json`, gitignored):
    - Outbound: `run-card` posts build/E2E/self-heal updates directly to each project's channel (`#reckn`, `#mi-nomina`, `#888buyer`).
    - Inbound: run `.\discord-bridge.ps1` to control live `herdr` TUIs from your phone (`!agents`, `!read 3744`, `!say 3744 /exit`, `!keys 3744 enter`, `!watch 3744` for auto-ping when `working -> idle`) plus `!status`, `!release`, `!pr`, `!fix`, `!e2e`, and 2-step `!ship` → `!confirm` (strictly locked to your `allowed_user_id` + configured channel IDs).
    - Fallback: webhook / `ntfy.sh` URL via `RUN_CARD_NOTIFY_URL` or `state/[<project>/]notify.local.md`.

---

## 6. Layout & Architecture

Engineering rules and hexagonal dependency boundaries live in `CLAUDE.md` and are mechanically verified on every test run by `_workflow/tests/test_architecture.py`.

- `CLAUDE.md` — Pragmatic Hexagonal + Screaming Architecture rules (`core/`, `adapters/`, thin CLI facades, module line ceilings).
- `_workflow/projects.yaml` — projects, Odoo boards, repos, branches, runtimes, Mac builder.
- `_workflow/run_card.py` + `_workflow/runcard/` + `run-card.ps1` — card lifecycle runner (`constants.py`, `core/`, `adapters/`, `commands/`, `cli.py`).
- `_workflow/discord_bridge.py` + `_workflow/bridge/` + `discord-bridge.ps1` — bi-directional Discord ↔ `herdr` / `run-card` bridge (`constants.py`, `core/`, `adapters/`, `handlers.py`, `app.py`).
- `_workflow/collect_brief.py` + `_workflow/brief/` — deterministic read-only brief collector (`constants.py`, `core/`, `adapters/`, `runner.py`) → `state/<project>/brief-DATE.md`.
- `_workflow/test_reckn.py` — deterministic `reckn-backend` test wrapper.
- `_workflow/release_check.py` — read-only Reck'N staging/prod release preflight.
- `_workflow/fetch_attachments.py` — Odoo task attachment downloader.
- `_workflow/tests/` — pytest suite including `test_architecture.py` (line-count and `core/`/`adapters/` import guards).
- `_workflow/sync_state.md`, `knowledge-routing.md`, `odoo-writes.md` — shared protocols.
- `state/<project>/` — sprint, daily, ops-log, and facts files (briefs are gitignored).
- `docs/guia-de-trabajo.html` — visual Spanish workflow reference.

Odoo and Fathom access reuse the llm-wiki tools (`tools/odoo-api`, `tools/fathom-api`); set `LLM_WIKI` if the wiki is not at `C:/Users/crono/GIT/appxcale/llm-wiki`.

---

## 7. Setup & Tests

```powershell
./install.ps1 -WhatIf     # preview skill junctions + global run-card shim
./install.ps1             # link skills into ~/.claude, ~/.config/opencode, ~/.gemini + install ~/.local/bin/run-card.cmd
./install.ps1 -Schedule   # also run collect_brief.py on weekdays at 07:00 (opt-in)
```

```powershell
cd _workflow
uv run --no-project --with pytest --with pyyaml python -m pytest -q tests
```
