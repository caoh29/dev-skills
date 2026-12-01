"""`run-card ios` — sync branch on the Mac builder over SSH and run minimal iOS action."""
from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path
from typing import Any

from runcard.adapters.mac_ssh import (
    build_ios_sync_script,
    launch_ios_app,
    run_ios_action,
    ssh_run,
)
from runcard.adapters.shell import launch_wt
from runcard.constants import DEFAULT_CONFIG, MAC_ENV_PREFIX, REPO_ROOT, RUN_CARD_SCRIPT
from runcard.core.config import get_mac_builder_target
from runcard.core.mobile import classify_ios_changes, resolve_ios_repos
from runcard.core.resolver import find_branch_for_card


def _build_wt_tabs(args: argparse.Namespace, selected_repos: list[str]) -> list[tuple[str, Path, str]]:
    config_path = getattr(args, "config", DEFAULT_CONFIG)
    tabs: list[tuple[str, Path, str]] = []
    for r in selected_repos:
        parts = [
            f"python '{RUN_CARD_SCRIPT}' --config '{config_path}' ios {args.card_id} --repo {r} --inline",
        ]
        if args.host:
            parts.append(f"--host {args.host}")
        if args.force_native:
            parts.append("--force-native")
        if args.no_launch:
            parts.append("--no-launch")
        tabs.append((f"ios:{r}", REPO_ROOT, " ".join(parts)))
    return tabs


def cmd_ios(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    ssh_target, mac_repos = get_mac_builder_target(cfg, host_override=args.host)
    branch, card_repos = find_branch_for_card(cfg, args.card_id)
    selected_repos = resolve_ios_repos(mac_repos, card_repos, args.repo)

    # Default: open one dedicated Windows Terminal tab per mobile repo so the caller shell stays free.
    if not args.inline and not args.dry_run:
        tabs = _build_wt_tabs(args, selected_repos)
        launch_wt(tabs, inline_hint="pass --inline to run here")
        print(f"[ios] opened {len(tabs)} Windows Terminal tab(s): {', '.join(t[0] for t in tabs)}")
        return 0

    for repo_name in selected_repos:
        remote_dir = mac_repos[repo_name]
        sync_script = build_ios_sync_script(remote_dir, branch)

        print(f"[ios] target={ssh_target} repo={repo_name} ({remote_dir}) branch={branch}")
        if args.dry_run:
            print(f"[dry-run] tab=ios:{repo_name} ssh {ssh_target} {shlex.quote(sync_script)}")
            if args.force_native:
                print(
                    f"[dry-run] action=native -> ssh {ssh_target} "
                    f"'{MAC_ENV_PREFIX} && cd {remote_dir} && pnpm install && pnpm prebuild && pnpm ios'"
                )
            continue

        sync_proc = ssh_run(ssh_target, sync_script)
        if sync_proc.returncode != 0:
            print(sync_proc.stderr.strip() or sync_proc.stdout.strip(), file=sys.stderr)
            return sync_proc.returncode

        changed_files = [line.strip() for line in sync_proc.stdout.splitlines() if line.strip()]
        action = classify_ios_changes(changed_files, force_native=args.force_native)
        print(f"[ios] changed_files={len(changed_files)} action={action}")

        rc_action = run_ios_action(ssh_target, remote_dir, action)
        if rc_action != 0:
            return rc_action

        if args.no_launch:
            print(f"[ios] sync/{action} done (--no-launch set; reload or run `pnpm ios` in Warp)")
            continue

        rc_launch = launch_ios_app(ssh_target, remote_dir)
        if rc_launch != 0:
            return rc_launch
    return 0
