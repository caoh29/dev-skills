"""Pure filtering and grouping rules for Odoo cards and GitHub errors."""
from __future__ import annotations

from typing import Any


def group_cards_by_stage(
    cards: list[dict[str, Any]],
    stages: list[str],
    closed_stages: list[str],
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """Group open cards by configured stage name (case-insensitive) plus any other open stages."""
    closed = {s.lower() for s in closed_stages}
    groups: dict[str, list[dict[str, Any]]] = {s.lower(): [] for s in stages}
    other: list[dict[str, Any]] = []
    for card in cards:
        stage_key = (card.get("stage") or "").strip().lower()
        if stage_key in closed:
            continue
        (groups[stage_key] if stage_key in groups else other).append(card)
    return groups, other


def is_uniform_failure(errors: dict[str, str], total_sources: int) -> bool:
    """Return True when every configured repo failed with the exact same error."""
    return bool(errors) and len(errors) == total_sources and len(set(errors.values())) == 1
