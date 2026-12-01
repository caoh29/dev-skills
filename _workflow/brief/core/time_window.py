"""Pure date/time window calculations and prior-brief timestamp resolution."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from brief.constants import (
    BRIEF_GLOB_PATTERN,
    BRIEF_HEADER_SCAN_BYTES,
    DEFAULT_SINCE_HOURS,
    GENERATED_AT_RE,
)


def parse_iso_dt(value: str, tz) -> datetime:
    """Parse an ISO date or datetime string, attaching `tz` when naive."""
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=tz)


def extract_generated_at(text: str, tz) -> datetime | None:
    """Extract a frontmatter `generated_at` timestamp from a brief header snippet."""
    match = GENERATED_AT_RE.search(text)
    if not match:
        return None
    try:
        return parse_iso_dt(match.group(1), tz)
    except ValueError:
        return None


def resolve_since(state_dir: Path, now: datetime, explicit: str | None = None) -> datetime:
    """Window start: --since, else the newest earlier brief's generated_at, else now-24h.

    Today's brief is ignored: it is the file this run replaces, and using it would
    shrink the window to the minutes since the last re-run.
    """
    if explicit:
        return parse_iso_dt(explicit, now.tzinfo)
    today = f"brief-{now.date().isoformat()}.md"
    base = Path(state_dir)
    briefs = sorted(p for p in base.glob(BRIEF_GLOB_PATTERN) if p.name != today) if base.exists() else []
    for brief in reversed(briefs):
        try:
            head = brief.read_text(encoding="utf-8")[:BRIEF_HEADER_SCAN_BYTES]
        except OSError:
            continue
        parsed = extract_generated_at(head, now.tzinfo)
        if parsed is not None:
            return parsed
    return now - timedelta(hours=DEFAULT_SINCE_HOURS)


def last_week_range(today: date) -> tuple[date, date]:
    """Return the previous Sunday-to-Saturday week (Odoo's week)."""
    this_sunday = this_week_start(today)
    start = this_sunday - timedelta(days=7)
    return start, start + timedelta(days=6)


def this_week_start(today: date) -> date:
    """Return the Sunday starting the current week."""
    return today - timedelta(days=(today.weekday() + 1) % 7)
