"""`run-card dev` — start local Docker services and Windows Terminal tabs."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from runcard.adapters.shell import launch_wt, run
from runcard.adapters.worktree import hydrate_worktree
from runcard.core.dev_plan import plan_dev_tabs
from runcard.core.resolver import find_branch_for_card


def build_dev_launch_plan(
    cfg: dict[str, Any],
    project: str,
    only_arg: str | None = None,
    card_id: str | None = None,
    migrate: bool = False,
    no_docker: bool = False,
    dry_run: bool = False,
    port: int | None = None,
) -> tuple[list[Path], list[tuple[str, Path, str]]]:
    """Return (docker_dirs, [(tab_title, cwd, ps_command), ...])."""
    branch: str | None = None
    if card_id:
        branch, _ = find_branch_for_card(cfg, card_id)

    docker_dirs, tabs, to_hydrate = plan_dev_tabs(
        cfg,
        project,
        only_arg=only_arg,
        branch=branch,
        migrate=migrate,
        no_docker=no_docker,
        port=port,
    )
    if not dry_run:
        for main_base, wt in to_hydrate:
            hydrate_worktree(main_base, wt)
    return docker_dirs, tabs


def cmd_dev(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    docker_dirs, tabs = build_dev_launch_plan(
        cfg,
        project=args.project,
        only_arg=args.only,
        card_id=args.card,
        migrate=args.migrate,
        no_docker=args.no_docker,
        dry_run=args.dry_run,
        port=getattr(args, "port", None),
    )

    for d in docker_dirs:
        if args.dry_run:
            print(f"[dry-run] docker compose -f {d / 'docker-compose.yml'} up -d (cwd={d})")
        else:
            print(f"[dev] docker compose up -d in {d}")
            run(["docker", "compose", "up", "-d"], cwd=d, capture=False)

    if args.dry_run:
        for title, cwd, ps_cmd in tabs:
            print(f"[dry-run] tab={title} cwd={cwd} cmd={ps_cmd}")
        return 0

    launch_wt(tabs)
    print(f"[dev] opened {len(tabs)} Windows Terminal tab(s) for {args.project}: {', '.join(t[0] for t in tabs)}")
    return 0
