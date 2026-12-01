"""`run-card plan` — prepare isolated worktree(s) and launch interactive planner runtime."""
from __future__ import annotations

import argparse
import shlex
from typing import Any

from runcard.adapters.runtime import build_runtime_command
from runcard.adapters.shell import run
from runcard.adapters.worktree import ensure_worktree
from runcard.core.config import get_runtime_cfg, worktree_path
from runcard.core.resolver import resolve_card_branch_and_repos


def cmd_plan(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    _, _, _, prompt_path, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="planner", project_arg=args.project, repos_arg=args.repos
    )
    runtime_name = args.runtime
    runtime_cfg = get_runtime_cfg(cfg, runtime_name)

    wts = [
        ensure_worktree(repo_cfg, branch, worktree_path(cfg, branch, repo_cfg["name"]), dry_run=args.dry_run)
        for repo_cfg in target_repos
    ]
    primary_dir, extra_dirs = wts[0], wts[1:]
    argv, env_overrides = build_runtime_command(
        runtime_name=runtime_name,
        runtime_cfg=runtime_cfg,
        prompt_file=prompt_path,
        primary_dir=primary_dir,
        extra_dirs=extra_dirs,
        interactive=True,
        use_herdr=args.herdr,
        model=args.model,
        effort=args.effort,
    )

    print(f"[plan] card={args.card_id} branch={branch} prompt={prompt_path}")
    print(f"[plan] cwd={primary_dir} cmd={' '.join(shlex.quote(a) for a in argv)}")
    if env_overrides:
        print(f"[plan] env={env_overrides}")
    if args.dry_run:
        return 0

    proc = run(argv, cwd=primary_dir, env=env_overrides, check=False, capture=False)
    return proc.returncode
