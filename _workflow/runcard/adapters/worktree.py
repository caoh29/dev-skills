"""Git worktree creation, hydration (.env + venv junctions), integration sync, and cleanup."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Any

from runcard.adapters.junctions import (
    extended_win_path,
    has_external_reparse_points,
    is_reparse_or_junction,
    unlink_worktree_junctions,
)
from runcard.adapters.shell import git, run
from runcard.constants import HYDRATE_ENV_FILES, HYDRATE_VENV_DIRS


def _link_dir_junction(src: Path, dst: Path) -> None:
    """Create a directory junction on Windows (or symlink elsewhere) without copying data."""
    if os.name == "nt":
        run(["cmd", "/c", "mklink", "/J", str(dst), str(src)], check=True)
    else:
        dst.symlink_to(src, target_is_directory=True)


def hydrate_worktree(repo_path: Path, wt_path: Path) -> list[str]:
    """Copy local .env files and link local Python venvs from main checkout into a new worktree."""
    hydrated: list[str] = []
    for rel_env in HYDRATE_ENV_FILES:
        src = repo_path / rel_env
        dst = wt_path / rel_env
        if src.is_file() and (not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            hydrated.append(rel_env)

    for rel_venv in HYDRATE_VENV_DIRS:
        src = repo_path / rel_venv
        dst = wt_path / rel_venv
        if src.is_dir() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            _link_dir_junction(src, dst)
            hydrated.append(f"{rel_venv} (junction)")
    return hydrated


def ensure_worktree(
    repo_cfg: dict[str, Any],
    branch: str,
    wt_path: Path,
    dry_run: bool = False,
) -> Path:
    repo_path = Path(repo_cfg["path"])
    integration = repo_cfg["integration_branch"]

    if wt_path.exists() and (wt_path / ".git").exists():
        hydrated = hydrate_worktree(repo_path, wt_path) if not dry_run else []
        extra = f" (hydrated: {', '.join(hydrated)})" if hydrated else ""
        print(f"[worktree] reuse {wt_path}{extra}")
        return wt_path

    # Git forbids checking out the same branch in two worktrees; reuse main checkout if already on it.
    if repo_path.exists():
        cur = git(repo_path, "branch", "--show-current", check=False)
        if cur.returncode == 0 and cur.stdout.strip() == branch:
            print(f"[worktree] branch {branch} is already checked out at {repo_path}; reusing it")
            return repo_path

    if dry_run:
        print(f"[dry-run] git -C {repo_path} fetch origin {integration}")
        print(f"[dry-run] git -C {repo_path} worktree add -b {branch} {wt_path} origin/{integration}")
        return wt_path

    wt_path.parent.mkdir(parents=True, exist_ok=True)
    git(repo_path, "fetch", "origin", integration)

    local_ref = git(repo_path, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False)
    remote_ref = git(repo_path, "show-ref", "--verify", "--quiet", f"refs/remotes/origin/{branch}", check=False)

    if local_ref.returncode == 0:
        git(repo_path, "worktree", "add", str(wt_path), branch)
    elif remote_ref.returncode == 0:
        git(repo_path, "worktree", "add", "-b", branch, str(wt_path), f"origin/{branch}")
    else:
        git(repo_path, "worktree", "add", "-b", branch, str(wt_path), f"origin/{integration}")

    hydrated = hydrate_worktree(repo_path, wt_path)
    extra = f" (hydrated: {', '.join(hydrated)})" if hydrated else ""
    print(f"[worktree] created {wt_path} on {branch}{extra}")
    return wt_path


def sync_local_integration(repo_cfg: dict[str, Any], branch: str) -> str:
    """Fetch origin/<integration> and fast-forward main checkout if clean."""
    repo_path = Path(repo_cfg["path"])
    integration = repo_cfg["integration_branch"]
    git(repo_path, "fetch", "origin", integration, check=False)

    dirty = git(repo_path, "status", "--porcelain", check=False).stdout.strip()
    if dirty:
        return f"fetched only (dirty working tree at {repo_path})"

    cur = git(repo_path, "branch", "--show-current", check=False).stdout.strip()
    if cur == branch:
        git(repo_path, "checkout", integration, check=False)
        cur = git(repo_path, "branch", "--show-current", check=False).stdout.strip()

    if cur == integration:
        pull = git(repo_path, "pull", "--ff-only", "origin", integration, check=False)
        if pull.returncode == 0:
            return f"pulled {integration}"
        return f"pull failed ({pull.stderr.strip()})"
    return f"fetched only (checked out on '{cur}')"


def remove_worktree(main_repo: Path, wt: Path, *, force: bool = False, dry_run: bool = False) -> bool:
    """Remove a worktree safely (guarding dirty trees, unlinking junctions, handling long Windows paths) and prune."""
    rm_args = ["worktree", "remove", *(["--force"] if force else []), str(wt)]
    if dry_run:
        print(f"[dry-run] git -C {main_repo} {' '.join(rm_args)}")
        print(f"[dry-run] git -C {main_repo} worktree prune")
        return True

    has_git = (wt / ".git").exists()
    if has_git and not force:
        dirty = git(wt, "status", "--porcelain", check=False).stdout.strip()
        if dirty:
            print(f"[clean] skipped dirty worktree {wt} (pass --force to remove)", file=sys.stderr)
            return False

    unlink_worktree_junctions(wt)
    rm_proc = git(main_repo, *rm_args, check=False) if has_git else None

    can_fallback = (not has_git) or force or (rm_proc is not None and rm_proc.returncode == 0)
    if wt.exists() and can_fallback:
        unlink_worktree_junctions(wt)
        if has_external_reparse_points(wt):
            print(
                f"[clean] warning: refusing recursive delete on {wt} (external reparse points remain).",
                file=sys.stderr,
            )
        elif os.name == "nt":
            run(["cmd", "/c", "rd", "/s", "/q", extended_win_path(wt)], check=False)
        else:
            shutil.rmtree(wt, ignore_errors=True)

    git(main_repo, "worktree", "prune", check=False)

    if not wt.exists():
        print(f"[clean] removed {wt}")
        parent = wt.parent
        if parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            print(f"[clean] removed empty folder {parent}")
        return True

    err = ((rm_proc.stderr or rm_proc.stdout).strip() if rm_proc else "directory still exists")
    print(
        f"[clean] warning: could not fully remove {wt} ({err or 'locked files or open terminal'}). "
        f"Git metadata pruned; delete folder manually once terminals close.",
        file=sys.stderr,
    )
    return False
