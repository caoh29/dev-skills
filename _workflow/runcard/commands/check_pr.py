"""`run-card check` and `run-card pr` commands."""
from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path
from typing import Any

from runcard.adapters.git_gate import check_worktree_gate
from runcard.adapters.github import create_pr, view_pr_raw
from runcard.adapters.shell import git
from runcard.commands.clean import cmd_clean
from runcard.core.config import worktree_path
from runcard.core.formatting import format_gate_results, format_pr_title
from runcard.core.quality_gate import RepoGateResult
from runcard.core.resolver import (
    derive_slug_from_prompt,
    resolve_card_branch_and_repos,
)


def print_gate_results(results: list[RepoGateResult]) -> None:
    for line in format_gate_results(results):
        print(line)


def cmd_check(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    _, project_cfg, _, _, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project
    )
    branch_prefix = (project_cfg.get("branch_prefix") or "").strip()
    results = [
        check_worktree_gate(
            repo_cfg["name"],
            worktree_path(cfg, branch, repo_cfg["name"]),
            card_id=args.card_id,
            branch_prefix=branch_prefix,
        )
        for repo_cfg in target_repos
    ]
    print_gate_results(results)
    return 0 if all(r.passed for r in results) else 1


def cmd_pr(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    """Push existing card branch(es) and open Draft PR(s) without re-running the builder."""
    _, project_cfg, _, prompt_path, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project, repos_arg=args.repos
    )
    branch_prefix = (project_cfg.get("branch_prefix") or "").strip()
    slug = derive_slug_from_prompt(prompt_path, args.card_id)
    pr_title = format_pr_title(branch_prefix, args.card_id, slug)

    for repo_cfg in target_repos:
        repo_path = Path(repo_cfg["path"])
        wt = worktree_path(cfg, branch, repo_cfg["name"])
        git_dir = wt if (wt.exists() and (wt / ".git").exists()) else repo_path

        # Verify the branch actually exists in this repo before pushing.
        ref = git(git_dir, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False)
        if ref.returncode != 0:
            print(f"[pr] {repo_cfg['name']}: branch {branch} not found locally; skipping.")
            continue

        if args.dry_run:
            print(f"[dry-run] git -C {git_dir} push -u origin {branch}")
            print(
                f"[dry-run] gh pr create --draft --base {repo_cfg['pr_target']} "
                f"--head {branch} --title {shlex.quote(pr_title)}"
            )
            continue

        push = git(git_dir, "push", "-u", "origin", branch, check=False)
        if push.returncode != 0:
            print(f"[pr] {repo_cfg['name']}: push failed: {push.stderr.strip()}", file=sys.stderr)
            return push.returncode
        print(f"[pr] {repo_cfg['name']}: pushed {branch}")

        existing = view_pr_raw(git_dir, branch, "url")
        if existing.returncode == 0 and existing.stdout.strip():
            print(f"[pr] {repo_cfg['name']}: PR already exists ({existing.stdout.strip()})")
            continue

        pr_body = f"Card `{args.card_id}` (`{branch}`).\n"
        pr_proc = create_pr(
            git_dir,
            base=repo_cfg["pr_target"],
            head=branch,
            title=pr_title,
            body=pr_body,
            draft=not args.ready,
        )
        if pr_proc.returncode != 0:
            print(f"[pr] {repo_cfg['name']}: failed: {pr_proc.stderr.strip()}", file=sys.stderr)
            return pr_proc.returncode
        print(f"[pr] {repo_cfg['name']}: created {pr_proc.stdout.strip()}")

    return 0


__all__ = ["cmd_check", "cmd_clean", "cmd_pr", "print_gate_results"]
