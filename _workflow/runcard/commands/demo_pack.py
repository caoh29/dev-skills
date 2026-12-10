"""`run-card demo-pack` — build a weekly Friday demo script + screenshot gallery from shipped cards."""
from __future__ import annotations

import argparse
import os
import webbrowser
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from runcard.adapters.shell import git
from runcard.constants import CardError, DEFAULT_DEMO_DAYS, DEFAULT_DEMO_MAX_SHOTS, REPO_ROOT, SCREENSHOT_EXTS
from runcard.core.demo_pack import (
    DemoCard,
    classify_demo_role,
    extract_demo_steps_and_caveats,
    extract_title,
    parse_merge_line,
    pick_key_screenshots,
)
from runcard.core.demo_render import render_demo_pack_html, render_demo_pack_md
from runcard.core.documents import extract_e2e_scenario


def _find_latest_card_artifacts(
    root: Path, card_id: str
) -> tuple[Path | None, Path | None, list[Path]]:
    """Locate the newest decisions/<id>.md, reports/<id>-notes.md, and reports/<id>-e2e/* images."""
    if not root.exists():
        return None, None, []

    batches = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True)
    decision_path: Path | None = None
    notes_path: Path | None = None
    shots: list[Path] = []

    for batch in batches:
        if decision_path is None:
            cand = batch / "decisions" / f"{card_id}.md"
            if cand.is_file():
                decision_path = cand
        if notes_path is None:
            cand = batch / "reports" / f"{card_id}-notes.md"
            if cand.is_file():
                notes_path = cand
        if not shots:
            ev = batch / "reports" / f"{card_id}-e2e"
            if ev.is_dir():
                found = [p for p in ev.iterdir() if p.is_file() and p.suffix.lower() in SCREENSHOT_EXTS]
                if found:
                    shots = found
        if decision_path and notes_path and shots:
            break
    return decision_path, notes_path, shots


def _collect_merged_cards(
    cfg: dict[str, Any],
    project_cfg: dict[str, Any],
    since_date: str,
    *,
    all_authors: bool,
    max_shots: int,
) -> list[DemoCard]:
    owner_emails = {e.lower() for e in (cfg.get("owner") or {}).get("git_emails") or []}
    grouped: dict[str, dict[str, Any]] = {}

    for repo in project_cfg.get("repos") or []:
        repo_path = Path(repo["path"])
        if not repo_path.exists():
            continue
        branch = repo.get("integration_branch") or "dev"
        proc = git(
            repo_path,
            "log",
            branch,
            "--first-parent",
            "--merges",
            f"--since={since_date}",
            "--date=short",
            "--format=%H|%ad|%ae|%s",
            check=False,
        )
        if proc.returncode != 0:
            continue
        for line in proc.stdout.splitlines():
            card_id, pr_label, merged_date, email, subject = parse_merge_line(line)
            if not card_id or not pr_label:
                continue
            if not all_authors and owner_emails and email not in owner_emails:
                continue
            entry = grouped.setdefault(
                card_id, {"repos": [], "prs": [], "subjects": [], "last_date": merged_date}
            )
            if repo["name"] not in entry["repos"]:
                entry["repos"].append(repo["name"])
            tag = f"{repo['name']}{pr_label}"
            if tag not in entry["prs"]:
                entry["prs"].append(tag)
            entry["subjects"].append(subject)
            if merged_date > entry["last_date"]:
                entry["last_date"] = merged_date

    p_root = Path(cfg["prompts_root"])
    cards: list[DemoCard] = []
    for card_id, meta in sorted(grouped.items()):
        decision_path, notes_path, all_shots = _find_latest_card_artifacts(p_root, card_id)
        decision_text = decision_path.read_text(encoding="utf-8", errors="replace") if decision_path else ""
        notes_text = notes_path.read_text(encoding="utf-8", errors="replace") if notes_path else ""
        scenario = extract_e2e_scenario(decision_path) if decision_path else None

        title = extract_title(card_id, decision_text, meta["subjects"])
        steps, caveats = extract_demo_steps_and_caveats(scenario, decision_text, notes_text)
        role = classify_demo_role(title, meta["repos"], f"{scenario or ''} {decision_text[:600]}")
        cards.append(
            DemoCard(
                card_id=card_id,
                title=title,
                repos=meta["repos"],
                prs=meta["prs"],
                last_merged_date=meta["last_date"],
                role=role,
                demo_steps=steps,
                caveats=caveats,
                screenshots=pick_key_screenshots(all_shots, max_shots=max_shots),
                total_screenshots=len(all_shots),
                decision_path=decision_path,
                notes_path=notes_path,
            )
        )
    return cards


def cmd_demo_pack(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    project_key = args.project
    projects = cfg.get("projects") or {}
    if project_key not in projects:
        raise CardError(f"Unknown project '{project_key}'")
    project_cfg = projects[project_key]
    project_name = project_cfg.get("odoo_project_name") or project_key

    today = date.today().isoformat()
    since_date = args.since or (date.today() - timedelta(days=DEFAULT_DEMO_DAYS)).isoformat()
    max_shots = args.max_shots if args.max_shots is not None else DEFAULT_DEMO_MAX_SHOTS

    cards = _collect_merged_cards(
        cfg, project_cfg, since_date, all_authors=args.all_authors, max_shots=max_shots
    )
    qa_accounts_path = REPO_ROOT / "state" / project_key / "qa-accounts.local.md"
    out_dir = Path(args.out) if args.out else (REPO_ROOT / "state" / project_key)
    out_dir.mkdir(parents=True, exist_ok=True)

    md_path = out_dir / f"demo-{today}.md"
    html_path = out_dir / f"demo-{today}.html"
    md_path.write_text(
        render_demo_pack_md(project_name, since_date, today, cards, qa_accounts_path=qa_accounts_path),
        encoding="utf-8",
    )
    html_path.write_text(
        render_demo_pack_html(project_name, since_date, today, cards),
        encoding="utf-8",
    )

    no_e2e = [c.card_id for c in cards if c.total_screenshots == 0]
    print(f"[demo-pack] {project_name} ({since_date} -> {today}): {len(cards)} card(s)")
    print(f"[demo-pack] markdown -> {md_path}")
    print(f"[demo-pack] html     -> {html_path}")
    if no_e2e:
        print(f"[demo-pack] WARNING: 0 E2E screenshots (dry-run manually): {', '.join(no_e2e)}")

    if args.open and html_path.exists():
        if os.name == "nt":
            os.startfile(str(html_path))  # type: ignore[attr-defined]
        else:
            webbrowser.open(html_path.resolve().as_uri())
    return 0
