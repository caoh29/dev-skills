"""`run-card fix` — iterate on QA feedback in the card worktree and auto-push headless commits."""
from __future__ import annotations

import argparse
import shlex
import sys
from typing import Any

from runcard.adapters.runtime import build_fix_command
from runcard.adapters.shell import git, run
from runcard.adapters.worktree import ensure_worktree
from runcard.core.config import get_runtime_cfg, worktree_path
from runcard.core.resolver import resolve_card_branch_and_repos


def cmd_fix(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    _, _, batch_dir, _, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project, repos_arg=args.repos
    )
    runtime_name = args.runtime
    runtime_cfg = get_runtime_cfg(cfg, runtime_name)

    wts = [
        ensure_worktree(repo_cfg, branch, worktree_path(cfg, branch, repo_cfg["name"]), dry_run=args.dry_run)
        for repo_cfg in target_repos
    ]
    primary_dir, extra_dirs = wts[0], wts[1:]
    decision_path = batch_dir / "decisions" / f"{args.card_id}.md"
    notes_path = batch_dir / "reports" / f"{args.card_id}-notes.md"
    interactive = args.interactive or not args.feedback

    argv, env_overrides = build_fix_command(
        runtime_name=runtime_name,
        runtime_cfg=runtime_cfg,
        primary_dir=primary_dir,
        extra_dirs=extra_dirs,
        decision_path=decision_path,
        branch=branch,
        feedback=args.feedback,
        interactive=interactive,
        use_herdr=args.herdr,
        model=args.model,
        effort=args.effort,
        notes_path=notes_path,
    )

    print(f"[fix] card={args.card_id} branch={branch} mode={'interactive' if interactive else 'headless'} runtime={runtime_name}")
    print(f"[fix] cwd={primary_dir} cmd={' '.join(shlex.quote(a) for a in argv)}")
    if env_overrides:
        print(f"[fix] env={env_overrides}")
    if args.dry_run:
        return 0

    before_shas = {
        repo_cfg["name"]: git(wt, "rev-parse", "HEAD", check=False).stdout.strip()
        for repo_cfg, wt in zip(target_repos, wts)
    }

    proc = run(argv, cwd=primary_dir, env=env_overrides, check=False, capture=False)
    if proc.returncode != 0:
        return proc.returncode

    if args.no_push or interactive:
        return 0

    for repo_cfg, wt in zip(target_repos, wts):
        after_sha = git(wt, "rev-parse", "HEAD", check=False).stdout.strip()
        dirty = git(wt, "status", "--porcelain", check=False).stdout.strip()
        if dirty:
            print(f"[fix] {repo_cfg['name']}: working tree dirty; skipping auto-push.", file=sys.stderr)
            continue
        if after_sha and after_sha != before_shas.get(repo_cfg["name"]):
            push = git(wt, "push", "origin", branch, check=False)
            if push.returncode != 0:
                print(f"[fix] {repo_cfg['name']}: push failed: {push.stderr.strip()}", file=sys.stderr)
                return push.returncode
            print(f"[fix] {repo_cfg['name']}: pushed new commit(s) to {branch}")

    return 0
