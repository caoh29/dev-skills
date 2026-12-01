"""Pure command parsing, access control, target resolution, and ship confirmation."""
from __future__ import annotations

import shlex
import sys
import time
from dataclasses import dataclass
from typing import Any

from bridge.constants import (
    COMMAND_PREFIX,
    DEFAULT_READ_LINES,
    E2E_MAX_HEAL,
    RAW_TAIL_COMMANDS,
    RELEASE_TARGETS,
    RUN_CARD_PY,
    SHIP_CONFIRM_TTL_SEC,
)


@dataclass
class PendingShip:
    card_id: str
    project: str
    created_at: float


def is_authorized(cfg: dict[str, Any], user_id: int, channel_id: int) -> str | None:
    """Return the project key for this channel if both user and channel are allowlisted, else None."""
    if int(user_id) != int(cfg["allowed_user_id"]):
        return None
    for proj, cid in (cfg.get("channels") or {}).items():
        if int(cid) == int(channel_id):
            return str(proj)
    return None


def parse_command(text: str) -> tuple[str, list[str]] | None:
    """Parse a `!cmd args...` message; returns None if not a command."""
    stripped = (text or "").strip()
    if not stripped.startswith(COMMAND_PREFIX):
        return None
    parts = stripped[len(COMMAND_PREFIX):].split(None, 1)
    if not parts:
        return None
    cmd = parts[0].lower()
    rest = parts[1].strip() if len(parts) > 1 else ""
    if cmd in RAW_TAIL_COMMANDS:
        # Preserve trailing message intact after first target/id token.
        sub = rest.split(None, 1)
        return (cmd, sub) if sub else (cmd, [])
    try:
        args = shlex.split(rest) if rest else []
    except ValueError:
        args = rest.split()
    return cmd, args


def resolve_herdr_target(agents: list[dict[str, Any]], query: str) -> dict[str, Any] | None:
    """Match a pane_id (e.g. wP:pD), terminal_id, or substring of title/cwd (e.g. 3744)."""
    q = (query or "").strip().lower()
    if not q:
        return None
    for agent in agents:
        if q in (str(agent.get("pane_id") or "").lower(), str(agent.get("terminal_id") or "").lower()):
            return agent
    # Prefer working panes when matching by substring (e.g. card id "3744").
    matches = [
        agent for agent in agents
        if q in str(agent.get("terminal_title_stripped") or "").lower()
        or q in str(agent.get("cwd") or "").lower()
    ]
    if not matches:
        return None
    working = [agent for agent in matches if agent.get("agent_status") == "working"]
    return working[0] if working else matches[0]


def parse_read_lines(args: list[str]) -> int:
    """Parse optional line count argument for `!read`."""
    return int(args[1]) if len(args) > 1 and args[1].isdigit() else DEFAULT_READ_LINES


def build_run_card_argv(cmd: str, args: list[str], project: str) -> list[str] | None:
    """Map a Discord command into a safe `run_card.py` argv (or None if invalid)."""
    base = [sys.executable, str(RUN_CARD_PY)]
    if cmd == "status":
        return [*base, "status"]
    if cmd == "release":
        target = args[0] if args and args[0] in RELEASE_TARGETS else "staging"
        return [*base, "release-check", "--target", target]
    if cmd == "pr" and args and args[0].isdigit():
        return [*base, "pr", args[0], "--project", project]
    if cmd == "fix" and len(args) >= 2 and args[0].isdigit():
        return [*base, "fix", args[0], args[1], "--project", project]
    if cmd == "e2e" and args and args[0].isdigit():
        argv = [*base, "e2e", args[0], "--project", project, "--max-heal", E2E_MAX_HEAL]
        if "skip" in args[1:] or "--skip-build" in args[1:]:
            argv.append("--skip-build")
        return argv
    if cmd == "ship-dry" and args and args[0].isdigit():
        return [*base, "ship", args[0], "--project", project, "--dry-run"]
    if cmd == "ship-exec" and args and args[0].isdigit():
        return [*base, "ship", args[0], "--project", project, "--yes"]
    return None


def verify_pending_ship(
    pending: dict[int, PendingShip],
    channel_id: int,
    card_id: str,
    now: float | None = None,
) -> PendingShip | None:
    """Consume and return a valid non-expired PendingShip for (channel_id, card_id), else None."""
    now_ts = now if now is not None else time.time()
    item = pending.get(channel_id)
    if not item or item.card_id != card_id:
        return None
    if (now_ts - item.created_at) > SHIP_CONFIRM_TTL_SEC:
        pending.pop(channel_id, None)
        return None
    return pending.pop(channel_id)
