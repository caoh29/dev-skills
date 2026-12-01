"""Orchestration and CLI entrypoint for deterministic morning brief collection."""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from brief.adapters.odoo_fathom import default_sources
from brief.constants import (
    DEFAULT_CONFIG,
    DEFAULT_STATE,
    DEFAULT_UNASSIGNED_STAGES,
    SHORT_ERROR_WIDTH,
    SourceUnavailable,
    Sources,
)
from brief.core.config import load_config
from brief.core.filtering import group_cards_by_stage
from brief.core.markdown import (
    format_unavailable,
    render_fathom_account,
    render_frontmatter,
    render_gh_section_body,
    render_git_repo,
    render_odoo_cards,
    render_timesheets,
    render_unassigned_cards,
    short_text,
)
from brief.core.time_window import last_week_range, resolve_since, this_week_start


def _odoo_section(key: str, cfg: dict[str, Any], sources: Sources, now: datetime) -> list[str]:
    proj = cfg["projects"][key]
    pid = proj["odoo_project_id"]
    out = [f"## Odoo — {proj['odoo_project_name']} (project {pid})", ""]
    try:
        odoo = sources.odoo()
        user = odoo.current_user()
    except Exception as exc:  # noqa: BLE001 — every source degrades independently
        return out + [format_unavailable("odoo", exc), ""]

    out.append(f"User (from API session): {user.get('name')} (uid {user.get('id')})")
    try:
        live_name = odoo.project_name(pid)
        if live_name != proj["odoo_project_name"]:
            out.append(
                f"> STALE: projects.yaml says project {pid} is \"{proj['odoo_project_name']}\" "
                f"but Odoo returns \"{live_name}\". Propose a projects.yaml fix."
            )
    except Exception as exc:  # noqa: BLE001
        out.append(format_unavailable("odoo:project_name", exc))
    out.append("")

    stages = cfg.get("stages", [])
    closed_stages = cfg.get("closed_stages", [])
    try:
        cards = odoo.cards(pid, user.get("id"))
        groups, other = group_cards_by_stage(cards, stages, closed_stages)
        out += render_odoo_cards(pid, stages, groups, other)
    except Exception as exc:  # noqa: BLE001
        out += [format_unavailable("odoo:cards", exc), ""]

    unassigned_stages = list(cfg.get("unassigned_stages", DEFAULT_UNASSIGNED_STAGES))
    try:
        rows = odoo.unassigned_cards(pid, unassigned_stages)
        out += render_unassigned_cards(pid, unassigned_stages, rows)
    except Exception as exc:  # noqa: BLE001
        out += [format_unavailable("odoo:unassigned", exc), ""]

    try:
        lw_start, lw_end = last_week_range(now.date())
        tw_start = this_week_start(now.date())
        last_hours = odoo.hours(pid, user.get("id"), lw_start, lw_end)
        cur_hours = odoo.hours(pid, user.get("id"), tw_start, now.date())
        out += render_timesheets(lw_start, lw_end, last_hours, tw_start, now.date(), cur_hours)
    except Exception as exc:  # noqa: BLE001
        out += [format_unavailable("odoo:timesheets", exc), ""]
    return out


def _git_section(key: str, cfg: dict[str, Any], sources: Sources, since: datetime) -> list[str]:
    emails = cfg.get("owner", {}).get("git_emails", [])
    out = [f"## Git — my commits since {since.isoformat(timespec='minutes')}", ""]
    for repo in cfg["projects"][key]["repos"]:
        name, path, integ = repo["name"], repo["path"], repo["integration_branch"]
        try:
            branch = sources.git.current_branch(path)
            try:
                ahead, behind = sources.git.ahead_behind(path, f"origin/{integ}")
                ab = f"+{ahead}/-{behind} vs origin/{integ}"
            except SourceUnavailable as exc:
                ab = f"ahead/behind vs origin/{integ} unknown ({short_text(exc, SHORT_ERROR_WIDTH)})"
            commits = sources.git.commits(path, since, emails)
        except Exception as exc:  # noqa: BLE001
            out += [f"### {name}", format_unavailable(f"git:{name}", exc), ""]
            continue
        out += render_git_repo(name, branch, ab, commits)
    return out


def _gh_section(key: str, cfg: dict[str, Any], sources: Sources) -> list[str]:
    out = ["## Open PRs (gh --author @me)", ""]
    repos = cfg["projects"][key]["repos"]
    errors: dict[str, str] = {}
    repo_prs: list[tuple[str, list[dict[str, Any]]]] = []
    for repo in repos:
        try:
            repo_prs.append((repo["name"], sources.gh.open_prs(repo["path"])))
        except Exception as exc:  # noqa: BLE001
            errors[repo["name"]] = str(exc)
    out += render_gh_section_body(len(repos), errors, repo_prs)
    return out


def _fathom_section(key: str, cfg: dict[str, Any], sources: Sources, since: datetime) -> list[str]:
    accounts = cfg["projects"][key].get("fathom_accounts", [])
    out = [
        f"## Fathom — new meetings since {since.isoformat(timespec='minutes')} "
        "(titles/ids only, not filtered by project)",
        "",
    ]
    try:
        fathom = sources.fathom()
    except Exception as exc:  # noqa: BLE001
        return out + [format_unavailable("fathom", exc), ""]
    for account in accounts:
        try:
            meetings = fathom.meetings(account, since)
        except Exception as exc:  # noqa: BLE001
            out.append(format_unavailable(f"fathom:{account}", exc))
            continue
        out += render_fathom_account(account, meetings)
    out.append("")
    return out


def build_brief(key: str, cfg: dict[str, Any], sources: Sources, since: datetime, now: datetime) -> str:
    """Collect every configured source for `key` and return the complete Markdown brief."""
    lines = render_frontmatter(key, since, now)
    lines += _odoo_section(key, cfg, sources, now)
    lines += _git_section(key, cfg, sources, since)
    lines += _gh_section(key, cfg, sources)
    lines += _fathom_section(key, cfg, sources, since)
    return "\n".join(lines).rstrip() + "\n"


def main(
    argv: list[str] | None = None,
    sources: Sources | None = None,
    now: datetime | None = None,
    config_path: Path | str = DEFAULT_CONFIG,
) -> int:
    """CLI entrypoint for morning brief generation."""
    cfg = load_config(config_path)
    keys = list(cfg["projects"])
    parser = argparse.ArgumentParser(
        description="Deterministic morning brief collector. No LLM, read-only against every source.",
    )
    parser.add_argument("--project", required=True, choices=keys + ["all"])
    parser.add_argument("--since", help="window start (ISO date or datetime); default: last brief or 24h")
    parser.add_argument("--out", help="output file, or '-' for stdout; with --project all, a directory or '-'")
    parser.add_argument("--state-dir", default=str(DEFAULT_STATE), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    now = now or datetime.now().astimezone()
    sources = sources or default_sources(cfg)
    state = Path(args.state_dir)
    selected = keys if args.project == "all" else [args.project]

    for key in selected:
        since = resolve_since(state / key, now, args.since)
        text = build_brief(key, cfg, sources, since, now)
        if args.out == "-":
            sys.stdout.write(text + "\n")
            continue
        if args.out and args.project != "all":
            target = Path(args.out)
        elif args.out:
            target = Path(args.out) / key / f"brief-{now.date().isoformat()}.md"
        else:
            target = state / key / f"brief-{now.date().isoformat()}.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"wrote {target}", file=sys.stderr)
    return 0
