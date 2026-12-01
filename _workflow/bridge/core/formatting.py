"""Pure formatting helpers for Discord responses, agent tables, and ANSI stripping."""
from __future__ import annotations

from typing import Any

from bridge.constants import (
    AGENT_TITLE_MAX_LEN,
    ANSI_ESCAPE_RE,
    DISCORD_CHUNK_LIMIT,
    HELP_TEXT,
)


def strip_ansi(text: str) -> str:
    """Strip ANSI escape sequences from terminal output."""
    return ANSI_ESCAPE_RE.sub("", text or "")


def format_agents_list(agents: list[dict[str, Any]]) -> str:
    """Render a compact Markdown list of live herdr TUI panes."""
    if not agents:
        return "No active herdr agents found."
    lines: list[str] = []
    for agent in agents:
        status = agent.get("agent_status") or "?"
        icon = "🟢" if status == "working" else "⚪"
        pane = agent.get("pane_id") or "?"
        kind = agent.get("agent") or "?"
        title = (agent.get("terminal_title_stripped") or "").strip()[:AGENT_TITLE_MAX_LEN]
        lines.append(f"{icon} `{pane}` [{kind}/{status}] {title}")
    return "\n".join(lines)


def format_discord_chunk(text: str, limit: int = DISCORD_CHUNK_LIMIT) -> str:
    """Wrap command or terminal output in a Discord code block within character limits."""
    clean = (text or "(no output)").strip()
    if len(clean) <= limit:
        return f"```\n{clean}\n```"
    return f"```\n... (truncated)\n{clean[-limit:]}\n```"


def format_help_text() -> str:
    """Return the bridge command help text."""
    return HELP_TEXT


def format_watch_alert(pane_id: str, title: str, status: str, screen: str) -> str:
    """Format the alert posted when a watched pane transitions out of `working`."""
    return (
        f"🔔 **TUI `{pane_id}` ({title}) is now `{status}`** "
        f"(reply with `!say {pane_id} <msg>` or `!say {pane_id} /exit`):\n"
        f"{format_discord_chunk(screen)}"
    )
