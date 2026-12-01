"""Centralized defaults, allowlists, limits, intervals, and regexes for the Discord bridge."""
from __future__ import annotations

import re
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
WORKFLOW_DIR = PACKAGE_DIR.parent
REPO_ROOT = WORKFLOW_DIR.parent
RUN_CARD_PY = WORKFLOW_DIR / "run_card.py"
DEFAULT_CONFIG = REPO_ROOT / "state" / "discord.local.json"

COMMAND_PREFIX = "!"
RAW_TAIL_COMMANDS = frozenset({"fix", "say"})
RELEASE_TARGETS = frozenset({"staging", "prod"})
ALLOWED_COMMANDS = frozenset({
    "help",
    "agents",
    "read",
    "say",
    "keys",
    "watch",
    "unwatch",
    "status",
    "release",
    "pr",
    "fix",
    "e2e",
    "ship",
    "confirm",
})
REQUIRED_CONFIG_KEYS: tuple[str, ...] = ("bot_token", "allowed_user_id", "channels")

SHIP_CONFIRM_TTL_SEC = 300
WATCH_POLL_INTERVAL_SEC = 10
WATCH_READ_LINES = 35
DEFAULT_READ_LINES = 40
E2E_MAX_HEAL = "2"

DISCORD_CHUNK_LIMIT = 1850
DISCORD_ERROR_CHUNK_LIMIT = 400
DISCORD_LIST_LIMIT = 1950
AGENT_TITLE_MAX_LEN = 55

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

HELP_TEXT = (
    "**run-card Discord Bridge**\n"
    "- `!agents` — list all live herdr TUI panes (`pane_id`, status, title)\n"
    "- `!read <id|pane> [lines]` — read live TUI screen (e.g. `!read 3744`)\n"
    "- `!say <id|pane> <msg>` — send a chat reply or `/exit` to a live TUI (e.g. `!say 3744 /exit`)\n"
    "- `!keys <id|pane> <key...>` — send raw keys (e.g. `!keys 3744 enter`)\n"
    "- `!watch <id|pane>` / `!unwatch <id|pane>` — auto-ping with TUI output when agent finishes (`working` → `idle`)\n"
    "- `!status` — active worktrees, PRs, and CI checks\n"
    "- `!release [staging|prod]` — Reck'N release preflight\n"
    "- `!pr <id>` — push branch(es) and open Draft PR(s)\n"
    "- `!fix <id> <feedback>` — headless fix + auto-push to Draft PR\n"
    "- `!e2e <id> [skip]` — Mac Simulator E2E with `--max-heal 2`\n"
    "- `!ship <id>` → shows dry-run plan; reply `!confirm <id>` within 5 min"
)
