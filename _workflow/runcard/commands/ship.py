"""`run-card ship` — verify PR checks, merge PRs, pull local integration, update Odoo, save Engram, clean worktrees."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from runcard.adapters.github import mark_pr_ready, merge_pr, view_pr
from runcard.adapters.odoo_engram import save_engram_decision, ship_update_odoo
from runcard.adapters.worktree import sync_local_integration
from runcard.commands.clean import cmd_clean
from runcard.core.documents import extract_ship_note, format_odoo_note_html
from runcard.core.resolver import resolve_card_branch_and_repos
from runcard.core.verdict import classify_pr_checks

PR_VIEW_FIELDS = "number,url,title,state,isDraft,mergeable,baseRefName,statusCheckRollup"


def _inspect_target_prs(
    target_repos: list[dict[str, Any]],
    branch: str,
    skip_checks: bool,
) -> tuple[list[dict[str, Any]], bool]:
    pr_records: list[dict[str, Any]] = []
    blocked = False
    for repo_cfg in target_repos:
        repo_path = Path(repo_cfg["path"])
        pr = view_pr(repo_path, branch, PR_VIEW_FIELDS)
        if not pr:
            pr_records.append({"repo_cfg": repo_cfg, "pr": None, "check_state": "NONE", "details": ["no PR found"]})
            continue
        check_state, details = classify_pr_checks(pr.get("statusCheckRollup"))
        pr_records.append({"repo_cfg": repo_cfg, "pr": pr, "check_state": check_state, "details": details})
        if pr.get("state") == "OPEN" and check_state in ("FAIL", "PENDING") and not skip_checks:
            blocked = True
    return pr_records, blocked


def cmd_ship(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    _, project_cfg, batch_dir, _, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project, repos_arg=args.repos
    )
    branch_prefix = (project_cfg.get("branch_prefix") or "").strip()
    tag = f"{branch_prefix}-{args.card_id}" if branch_prefix else args.card_id

    pr_records, blocked = _inspect_target_prs(target_repos, branch, args.skip_checks)
    pr_urls = [rec["pr"]["url"] for rec in pr_records if rec["pr"]]
    plain_note = extract_ship_note(args.card_id, branch, pr_urls, batch_dir=batch_dir, explicit_note=args.note)
    note_html = format_odoo_note_html(plain_note)

    print(f"[ship] card={tag} branch={branch} project={project_cfg['odoo_project_name']} (id={project_cfg['odoo_project_id']})")
    for rec in pr_records:
        name = rec["repo_cfg"]["name"]
        pr = rec["pr"]
        if not pr:
            print(f"  - {name}: no PR for branch {branch}")
            continue
        draft_lbl = " [DRAFT]" if pr.get("isDraft") else ""
        print(
            f"  - {name}: PR #{pr['number']}{draft_lbl} ({pr['state']} -> {pr['baseRefName']}) "
            f"checks={rec['check_state']} ({', '.join(rec['details'])}) {pr['url']}"
        )

    print(f"  - Odoo: move to '{args.stage}' + post chatter note: {plain_note}")
    print(f"  - Engram: save shipped decision (project={target_repos[0]['name']})")
    print(f"  - Worktrees: {'keep' if args.keep_worktrees else 'clean'}")

    if not pr_urls and not args.allow_no_pr:
        print(
            f"error: no PRs found for branch {branch}. "
            f"Push and open PRs first (e.g. `run-card pr {args.card_id}`), or pass --allow-no-pr.",
            file=sys.stderr,
        )
        return 1

    missing_repos = [rec["repo_cfg"]["name"] for rec in pr_records if not rec["pr"]]
    if (
        len(target_repos) > 1
        and pr_urls
        and missing_repos
        and not getattr(args, "allow_partial", False)
        and not args.allow_no_pr
    ):
        print(
            f"[ship] blocked: missing PR(s) for {', '.join(missing_repos)} on multi-repo card {args.card_id}. "
            f"Run `run-card pr {args.card_id}` first, or pass --allow-partial.",
            file=sys.stderr,
        )
        return 1

    if blocked:
        print("error: PR checks are not green (pass --skip-checks to override).", file=sys.stderr)
        return 1

    if args.dry_run:
        print("[dry-run] no PRs merged, no Odoo/Engram writes, no worktrees removed.")
        return 0

    if not args.yes:
        ans = input("Proceed with merge, local pull, Odoo update, Engram save, and clean? [y/N]: ").strip().lower()
        if ans not in ("y", "yes"):
            print("[ship] aborted by user.")
            return 1

    for rec in pr_records:
        repo_cfg = rec["repo_cfg"]
        repo_path = Path(repo_cfg["path"])
        pr = rec["pr"]
        if pr and pr.get("state") == "OPEN":
            if pr.get("isDraft"):
                rdy = mark_pr_ready(repo_path, pr["number"])
                if rdy.returncode != 0:
                    print(f"[ship] {repo_cfg['name']}: gh pr ready failed: {rdy.stderr.strip()}", file=sys.stderr)
                    return rdy.returncode
            mrg = merge_pr(repo_path, pr["number"])
            if mrg.returncode != 0:
                print(f"[ship] {repo_cfg['name']}: gh pr merge failed: {mrg.stderr.strip()}", file=sys.stderr)
                return mrg.returncode
            print(f"[ship] {repo_cfg['name']}: merged PR #{pr['number']}")
        sync_msg = sync_local_integration(repo_cfg, branch)
        print(f"[ship] {repo_cfg['name']}: local {sync_msg}")

    if not args.no_odoo:
        odoo_res = ship_update_odoo(
            cfg,
            project_id=int(project_cfg["odoo_project_id"]),
            card_id=args.card_id,
            stage_name=args.stage,
            note_html=note_html,
        )
        print(f"[ship] Odoo updated: stage='{odoo_res['stage']}' note_id={odoo_res['note_id']} ({odoo_res['name']})")

    if not args.no_engram:
        title = f"Shipped {tag} ({branch})"
        body = (
            f"What: Merged PR(s) for {branch} and moved Odoo #{args.card_id} to {args.stage}. "
            f"Where: {', '.join(r['name'] for r in target_repos)}. "
            f"PRs: {', '.join(pr_urls) or 'none'}."
        )
        ok, msg = save_engram_decision(title, body, target_repos[0]["name"])
        if ok:
            print(f"[ship] Engram saved: {msg}")
        elif msg != "engram not installed":
            print(f"[ship] Engram save warning: {msg}", file=sys.stderr)

    if not args.keep_worktrees:
        clean_args = argparse.Namespace(card_id=args.card_id, force=False, dry_run=False)
        cmd_clean(clean_args, cfg)

    return 0
