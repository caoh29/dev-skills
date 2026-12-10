"""`run-card clean` — remove card worktree(s) or sweep merged/orphaned worktrees safely."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from runcard.adapters.shell import git
from runcard.adapters.worktree import remove_worktree
from runcard.constants import CardError
from runcard.core.resolver import find_branch_for_card


def _all_repo_configs(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        r["name"]: r
        for proj in cfg.get("projects", {}).values()
        for r in proj.get("repos", [])
    }


def _clean_single_card(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    branch, _ = find_branch_for_card(cfg, args.card_id)
    branch_dir = Path(cfg["worktrees_root"]) / branch
    if not branch_dir.exists():
        print(f"[clean] nothing to remove at {branch_dir}")
        return 0

    all_repos = _all_repo_configs(cfg)
    for wt in sorted(branch_dir.iterdir()):
        if not wt.is_dir():
            continue
        repo_cfg = all_repos.get(wt.name)
        if not repo_cfg:
            print(f"[clean] skipping unknown repo folder {wt}")
            continue
        remove_worktree(Path(repo_cfg["path"]), wt, force=args.force, dry_run=args.dry_run)

    if not args.dry_run and branch_dir.exists() and not any(branch_dir.iterdir()):
        branch_dir.rmdir()
        print(f"[clean] removed empty folder {branch_dir}")
    return 0


def _clean_merged(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    wt_root = Path(cfg["worktrees_root"])
    if not wt_root.is_dir():
        print(f"[clean] nothing to remove at {wt_root}")
        return 0

    all_repos = _all_repo_configs(cfg)
    removed_merged = 0
    removed_orphans = 0
    skipped_dirty = 0
    kept_unmerged = 0

    for branch_dir in sorted(wt_root.iterdir()):
        if not branch_dir.is_dir():
            continue
        entries = [p for p in sorted(branch_dir.iterdir()) if p.is_dir()]
        if not entries:
            if not any(branch_dir.iterdir()):
                if args.dry_run:
                    print(f"[dry-run] remove empty folder {branch_dir}")
                else:
                    branch_dir.rmdir()
                    print(f"[clean] removed empty folder {branch_dir}")
            continue

        for wt in entries:
            label = f"{branch_dir.name}/{wt.name}"
            repo_cfg = all_repos.get(wt.name)
            if not repo_cfg:
                print(f"[clean] skip {label} (unknown repo)")
                continue

            main_repo = Path(repo_cfg["path"])
            if not (wt / ".git").exists():
                if args.dry_run:
                    print(f"[dry-run] remove orphan {label} (no .git)")
                    removed_orphans += 1
                elif remove_worktree(main_repo, wt, force=True, dry_run=False):
                    removed_orphans += 1
                continue

            integration = repo_cfg["integration_branch"]
            merged = git(wt, "merge-base", "--is-ancestor", "HEAD", f"origin/{integration}", check=False)
            if merged.returncode != 0:
                print(f"[clean] keep {label} (not merged into origin/{integration})")
                kept_unmerged += 1
                continue

            dirty = git(wt, "status", "--porcelain", check=False).stdout.strip()
            if dirty and not args.force:
                count = len(dirty.splitlines())
                print(f"[clean] skip {label} (merged, but dirty: {count} change(s); pass --force to remove)")
                skipped_dirty += 1
                continue

            if args.dry_run:
                print(f"[dry-run] remove merged {label} (merged into origin/{integration})")
                removed_merged += 1
            elif remove_worktree(main_repo, wt, force=args.force, dry_run=False):
                removed_merged += 1

        if not args.dry_run and branch_dir.exists() and not any(branch_dir.iterdir()):
            branch_dir.rmdir()
            print(f"[clean] removed empty folder {branch_dir}")

    verb = "would remove" if args.dry_run else "removed"
    print(
        f"[clean] summary: {verb} {removed_merged} merged + {removed_orphans} orphan(s); "
        f"skipped {skipped_dirty} dirty; kept {kept_unmerged} unmerged."
    )
    return 0


def cmd_clean(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    merged = bool(getattr(args, "merged", False))
    card_id = getattr(args, "card_id", None)
    if merged and card_id:
        raise CardError("Cannot combine a card_id with --merged.")
    if not merged and not card_id:
        raise CardError("Specify a card_id or pass --merged.")
    if merged:
        return _clean_merged(args, cfg)
    return _clean_single_card(args, cfg)
