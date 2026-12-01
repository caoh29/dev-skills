"""`run-card status` — inspect active worktrees, commits ahead, PRs, and CI checks."""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path
from typing import Any

from runcard.adapters.github import view_pr
from runcard.adapters.shell import git
from runcard.core.formatting import format_status_table
from runcard.core.verdict import classify_pr_checks

STATUS_PR_FIELDS = "number,state,isDraft,statusCheckRollup"


def collect_worktree_status(cfg: dict[str, Any], include_pr: bool = True) -> list[dict[str, Any]]:
    """Inspect every active worktree under worktrees_root."""
    wt_root = Path(cfg["worktrees_root"])
    if not wt_root.exists():
        return []

    integration_by_repo = {
        r["name"]: r["integration_branch"]
        for proj in cfg.get("projects", {}).values()
        for r in proj.get("repos", [])
    }

    has_gh = include_pr and bool(shutil.which("gh"))
    rows: list[dict[str, Any]] = []
    for branch_dir in sorted(wt_root.iterdir()):
        if not branch_dir.is_dir():
            continue
        branch = branch_dir.name
        for wt in sorted(branch_dir.iterdir()):
            if not wt.is_dir() or not (wt / ".git").exists():
                continue
            repo_name = wt.name
            dirty_lines = [line for line in git(wt, "status", "--porcelain", check=False).stdout.splitlines() if line.strip()]
            integration = integration_by_repo.get(repo_name, "dev")
            ahead_proc = git(wt, "rev-list", "--count", f"origin/{integration}..HEAD", check=False)
            ahead = ahead_proc.stdout.strip() if ahead_proc.returncode == 0 else "?"

            pr_str = "-"
            checks_str = "-"
            if has_gh:
                pr = view_pr(wt, branch, STATUS_PR_FIELDS)
                if pr:
                    draft = " DRAFT" if pr.get("isDraft") else ""
                    pr_str = f"#{pr['number']} ({pr['state']}{draft})"
                    c_state, c_details = classify_pr_checks(pr.get("statusCheckRollup"))
                    checks_str = f"{c_state} ({', '.join(c_details)})"

            rows.append(
                {
                    "branch": branch,
                    "repo": repo_name,
                    "dirty": len(dirty_lines),
                    "ahead": ahead,
                    "pr": pr_str,
                    "checks": checks_str,
                }
            )
    return rows


def cmd_status(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    rows = collect_worktree_status(cfg, include_pr=not args.no_pr)
    print(format_status_table(rows, str(cfg["worktrees_root"])))
    return 0
