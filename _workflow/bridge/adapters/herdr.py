"""Subprocess adapter for `herdr agent` CLI operations."""
from __future__ import annotations

import json
import subprocess
from typing import Any

from bridge.adapters.runner import run_argv
from bridge.constants import DEFAULT_READ_LINES
from bridge.core.formatting import strip_ansi


def list_herdr_agents() -> list[dict[str, Any]]:
    """Query `herdr agent list` and return the agent list (empty if herdr unavailable)."""
    proc = subprocess.run(
        ["herdr", "agent", "list"],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    try:
        data = json.loads(proc.stdout)
        return list((data.get("result") or {}).get("agents") or [])
    except json.JSONDecodeError:
        return []


def read_herdr_pane(pane_id: str, lines: int = DEFAULT_READ_LINES) -> str:
    """Read recent screen output from a live herdr TUI pane."""
    proc = subprocess.run(
        ["herdr", "agent", "read", pane_id, "--lines", str(lines)],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    raw = proc.stdout.strip() or proc.stderr.strip()
    try:
        parsed = json.loads(raw)
        res = parsed.get("result") or {}
        text = res.get("text") or res.get("output") or res.get("content") or raw
        return strip_ansi(str(text))
    except json.JSONDecodeError:
        return strip_ansi(raw)


async def prompt_herdr_pane(pane_id: str, message: str) -> tuple[int, str]:
    """Send a chat prompt or slash command to a live herdr TUI pane."""
    return await run_argv(["herdr", "agent", "prompt", pane_id, message])


async def send_herdr_keys(pane_id: str, keys: list[str]) -> tuple[int, str]:
    """Send raw keystrokes to a live herdr TUI pane."""
    return await run_argv(["herdr", "agent", "send-keys", pane_id, *keys])
