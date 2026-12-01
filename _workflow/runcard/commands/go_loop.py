"""Interactive lifecycle loop and post-merge smoke check for `run-card go`."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Callable

from runcard.adapters.shell import git
from runcard.commands.check_pr import cmd_pr
from runcard.commands.fix import cmd_fix
from runcard.commands.ios import cmd_ios
from runcard.commands.ship import cmd_ship
from runcard.constants import DEFAULT_CONFIG, DEFAULT_ODOO_STAGE


def run_dev_smoke(target_repos: list[dict[str, Any]]) -> None:
    """Post-merge sanity check on updated integration branches across touched repos."""
    print("\n[smoke] Post-merge integration branch status:")
    for repo_cfg in target_repos:
        repo_path = Path(repo_cfg["path"])
        integration = repo_cfg["integration_branch"]
        cur = git(repo_path, "branch", "--show-current", check=False).stdout.strip()
        dirty = git(repo_path, "status", "--porcelain", check=False).stdout.strip()
        head = git(repo_path, "log", "-n", "3", "--oneline", f"origin/{integration}", check=False).stdout.strip()
        print(f"  - {repo_cfg['name']} (branch={cur}, dirty={'yes' if dirty else 'no'}):")
        for line in head.splitlines():
            print(f"      {line}")


def run_interactive_loop(
    args: argparse.Namespace,
    cfg: dict[str, Any],
    target_repos: list[dict[str, Any]],
    mobile_repos: list[str],
    interactive_mode: bool,
    run_all_e2e: Callable[[bool], int],
) -> int:
    while True:
        choice = input(
            f"\n[go {args.card_id}] Next? [f] fix | [e] e2e (sim) | [i] ios (iPhone) | [p] push/PR | [s] ship | [q] quit: "
        ).strip().lower()
        if choice in ("q", "quit", ""):
            print(f"[go] exiting. Resume anytime with `run-card status` or `run-card ship {args.card_id}`.")
            return 0
        if choice == "f":
            fb = input("QA feedback (leave empty for interactive TUI): ").strip() or None
            cmd_fix(
                argparse.Namespace(
                    card_id=args.card_id, feedback=fb, project=args.project, repos=args.repos,
                    runtime=args.build_runtime, model=args.build_model, effort=args.build_effort,
                    interactive=(fb is None) or interactive_mode, herdr=args.herdr, no_push=False, dry_run=False,
                ),
                cfg,
            )
        elif choice == "e":
            skip_ans = input("Skip Simulator rebuild (--skip-build)? [Y/n]: ").strip().lower()
            run_all_e2e(skip_ans not in ("n", "no"))
        elif choice == "i":
            cmd_ios(
                argparse.Namespace(
                    card_id=args.card_id, repo=",".join(mobile_repos) if mobile_repos else None,
                    host=None, force_native=False, no_launch=False, inline=False, dry_run=False,
                    config=getattr(args, "config", DEFAULT_CONFIG),
                ),
                cfg,
            )
        elif choice == "p":
            cmd_pr(
                argparse.Namespace(
                    card_id=args.card_id, project=args.project, repos=args.repos, ready=False, dry_run=False
                ),
                cfg,
            )
        elif choice == "s":
            rc_ship = cmd_ship(
                argparse.Namespace(
                    card_id=args.card_id, project=args.project, repos=args.repos, stage=DEFAULT_ODOO_STAGE,
                    note=None, skip_checks=False, allow_no_pr=False, no_odoo=False, no_engram=False,
                    keep_worktrees=False, yes=False, dry_run=False,
                ),
                cfg,
            )
            if rc_ship == 0:
                smoke_ans = input("[go] Card shipped! Run post-merge smoke check on integration branch? [Y/n]: ").strip().lower()
                if smoke_ans not in ("n", "no"):
                    run_dev_smoke(target_repos)
                print(f"[go] card {args.card_id} lifecycle complete.")
                return 0
        else:
            print("Choose one of: f, e, i, p, s, q")
