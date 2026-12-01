"""Pure state-transition detection for watched herdr agent panes."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class WatchEntry:
    channel_id: int
    last_status: str
    label: str


@dataclass(frozen=True)
class WatchTransition:
    pane_id: str
    channel_id: int
    title: str
    new_status: str


def detect_watch_transitions(
    watched: dict[str, WatchEntry],
    agents: list[dict[str, Any]],
) -> tuple[dict[str, WatchEntry], list[WatchTransition]]:
    """Compute updated watch entries and `working -> non-working` transitions."""
    by_pane = {str(agent.get("pane_id")): agent for agent in agents}
    updated: dict[str, WatchEntry] = dict(watched)
    transitions: list[WatchTransition] = []

    for pane_id, entry in list(watched.items()):
        agent = by_pane.get(pane_id)
        if not agent:
            continue
        cur_status = str(agent.get("agent_status") or "unknown")
        title = str(agent.get("terminal_title_stripped") or entry.label)
        if entry.last_status == "working" and cur_status != "working":
            transitions.append(
                WatchTransition(
                    pane_id=pane_id,
                    channel_id=entry.channel_id,
                    title=title,
                    new_status=cur_status,
                )
            )
        updated[pane_id] = WatchEntry(
            channel_id=entry.channel_id,
            last_status=cur_status,
            label=title,
        )

    return updated, transitions
