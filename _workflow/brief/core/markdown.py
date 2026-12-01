"""Pure Markdown rendering helpers for every brief section."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from brief.constants import (
    GENERATOR_LABEL,
    MAX_COMMITS,
    MAX_MEETINGS,
    MAX_PER_STAGE,
    MAX_PRS,
    MAX_UNASSIGNED,
    NAME_WIDTH,
    REASON_WIDTH,
    TITLE_WIDTH,
)
from brief.core.config import task_url
from brief.core.filtering import is_uniform_failure


def short_text(text: Any, width: int = NAME_WIDTH) -> str:
    """Collapse whitespace and truncate to `width` characters with an ellipsis."""
    collapsed = " ".join(str(text or "").split())
    return collapsed if len(collapsed) <= width else collapsed[: width - 1] + "…"


def format_unavailable(source: str, err: BaseException | str) -> str:
    """Format a degraded-source blockquote line."""
    return f"> source {source} unavailable: {short_text(err, REASON_WIDTH)}"


def format_more(total: int, shown: int) -> list[str]:
    """Return a compact overflow bullet when items exceed the per-section cap."""
    return [f"- … {total - shown} more"] if total > shown else []


def render_frontmatter(key: str, since: datetime, now: datetime) -> list[str]:
    """Render YAML frontmatter and top-level brief title."""
    return [
        "---",
        f"project: {key}",
        f"generated_at: {now.isoformat(timespec='seconds')}",
        f"since: {since.isoformat(timespec='seconds')}",
        f"generator: {GENERATOR_LABEL}",
        "---",
        "",
        f"# Brief — {key} — {now.date().isoformat()}",
        "",
    ]


def render_odoo_cards(
    project_id: int,
    stages: list[str],
    groups: dict[str, list[dict[str, Any]]],
    other: list[dict[str, Any]],
) -> list[str]:
    """Render assigned Odoo cards grouped in board order."""
    out = ["### My cards by stage"]
    for stage in stages:
        rows = groups[stage.lower()]
        out.append(f"**{stage}** ({len(rows)})")
        for card in rows[:MAX_PER_STAGE]:
            out.append(f"- [#{card['id']}]({task_url(project_id, card['id'])}) {short_text(card.get('name'))}")
        out += format_more(len(rows), MAX_PER_STAGE)
    if other:
        out.append(f"**Other open stages** ({len(other)})")
        for card in other[:MAX_PER_STAGE]:
            out.append(
                f"- [#{card['id']}]({task_url(project_id, card['id'])}) "
                f"[{card.get('stage')}] {short_text(card.get('name'))}"
            )
        out += format_more(len(other), MAX_PER_STAGE)
    out.append("")
    return out


def render_unassigned_cards(
    project_id: int,
    stage_names: list[str],
    rows: list[dict[str, Any]],
) -> list[str]:
    """Render unassigned Intake / Current Sprint cards."""
    out = [f"### Unassigned in {' / '.join(stage_names)} ({len(rows)})"]
    for card in rows[:MAX_UNASSIGNED]:
        out.append(
            f"- [#{card['id']}]({task_url(project_id, card['id'])}) "
            f"[{card.get('stage')}] {short_text(card.get('name'))}"
        )
    out += format_more(len(rows), MAX_UNASSIGNED)
    out.append("")
    return out


def render_timesheets(
    lw_start: date,
    lw_end: date,
    last_hours: float,
    tw_start: date,
    today: date,
    cur_hours: float,
) -> list[str]:
    """Render last-week and current-week Odoo timesheet hours."""
    return [
        "### Timesheets (mine, this project)",
        f"- Last week {lw_start.isoformat()}..{lw_end.isoformat()}: {float(last_hours):.1f} h",
        f"- This week {tw_start.isoformat()}..{today.isoformat()}: {float(cur_hours):.1f} h",
        "",
    ]


def render_git_repo(name: str, branch: str, ab_label: str, commits: list[dict[str, Any]]) -> list[str]:
    """Render a single repository's branch status and recent commits."""
    out = [f"### {name} — on `{branch}`, {ab_label}, {len(commits)} commit(s)"]
    for commit in commits[:MAX_COMMITS]:
        out.append(f"- {commit.get('sha')} {str(commit.get('date', ''))[:16]} {short_text(commit.get('subject'))}")
    out += format_more(len(commits), MAX_COMMITS)
    out.append("")
    return out


def render_gh_section_body(
    repo_count: int,
    errors: dict[str, str],
    repo_prs: list[tuple[str, list[dict[str, Any]]]],
) -> list[str]:
    """Render open PR lines and degraded-source notices."""
    if is_uniform_failure(errors, repo_count):
        return [format_unavailable("gh", next(iter(errors.values()))), ""]

    lines: list[str] = []
    for repo_name, prs in repo_prs:
        for pr in prs[:MAX_PRS]:
            draft = " (draft)" if pr.get("draft") else ""
            lines.append(
                f"- {repo_name} #{pr.get('number')}{draft} {pr.get('head')} -> {pr.get('base')}: "
                f"{short_text(pr.get('title'), TITLE_WIDTH)} {pr.get('url', '')}"
            )
    out = [format_unavailable(f"gh:{name}", reason) for name, reason in errors.items()]
    out += lines or ["- none"]
    out.append("")
    return out


def render_fathom_account(account: str, meetings: list[dict[str, Any]]) -> list[str]:
    """Render Fathom meeting titles and IDs for one configured account."""
    out = [f"**{account}** ({len(meetings)})"]
    for meeting in meetings[:MAX_MEETINGS]:
        out.append(
            f"- {str(meeting.get('started_at') or '')[:16]} `{meeting.get('id')}` "
            f"{short_text(meeting.get('title'), TITLE_WIDTH)}"
        )
    out += format_more(len(meetings), MAX_MEETINGS)
    return out
