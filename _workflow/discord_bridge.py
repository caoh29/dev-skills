#!/usr/bin/env python3
"""Thin CLI entrypoint and compatibility facade for the `bridge` package."""
from __future__ import annotations

from bridge.adapters.config import load_bot_config
from bridge.adapters.herdr import list_herdr_agents, read_herdr_pane
from bridge.app import main, run_bot
from bridge.constants import DEFAULT_CONFIG, RUN_CARD_PY, SHIP_CONFIRM_TTL_SEC
from bridge.core.commands import (
    PendingShip,
    build_run_card_argv,
    is_authorized,
    parse_command,
    resolve_herdr_target,
    verify_pending_ship,
)
from bridge.core.formatting import format_agents_list, format_discord_chunk, strip_ansi
from bridge.core.watcher import WatchEntry, WatchTransition, detect_watch_transitions

__all__ = [
    "DEFAULT_CONFIG",
    "PendingShip",
    "RUN_CARD_PY",
    "SHIP_CONFIRM_TTL_SEC",
    "WatchEntry",
    "WatchTransition",
    "build_run_card_argv",
    "detect_watch_transitions",
    "format_agents_list",
    "format_discord_chunk",
    "is_authorized",
    "list_herdr_agents",
    "load_bot_config",
    "main",
    "parse_command",
    "read_herdr_pane",
    "resolve_herdr_target",
    "run_bot",
    "strip_ansi",
    "verify_pending_ship",
]

if __name__ == "__main__":
    raise SystemExit(main())
