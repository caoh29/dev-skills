"""Safe Windows NTFS junction / symlink detection, unlinking, and extended-path helpers."""
from __future__ import annotations

import os
from pathlib import Path

from runcard.constants import FILE_ATTRIBUTE_REPARSE_POINT, WORKTREE_JUNCTION_SUBPATHS


def is_reparse_or_junction(path: Path) -> bool:
    """Return True if path is a symlink, Windows NTFS junction, or other reparse point."""
    try:
        if path.is_symlink():
            return True
        isjunction = getattr(os.path, "isjunction", None)
        if callable(isjunction) and isjunction(path):
            return True
        attrs = getattr(path.lstat(), "st_file_attributes", 0)
        return bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return False


def unlink_reparse(path: Path) -> None:
    """Remove ONLY a junction or symlink itself, never its target contents."""
    if os.name == "nt":
        try:
            os.rmdir(path)
        except OSError:
            path.unlink()
    else:
        path.unlink()


def unlink_worktree_junctions(wt: Path) -> list[Path]:
    """Unlink top-level and known venv/node_modules junctions inside a worktree safely."""
    if not wt.exists() or is_reparse_or_junction(wt) or not wt.is_dir():
        return []
    candidates: list[Path] = []
    seen: set[str] = set()
    raw_paths = sorted(wt.iterdir()) + [wt / rel for rel in WORKTREE_JUNCTION_SUBPATHS]
    for p in raw_paths:
        key = os.path.normcase(str(p))
        if key not in seen:
            seen.add(key)
            candidates.append(p)
    unlinked: list[Path] = []
    for p in candidates:
        if is_reparse_or_junction(p):
            unlink_reparse(p)
            unlinked.append(p)
    return unlinked


def extended_win_path(path: Path) -> str:
    """Return Windows \\\\?\\ extended-length path so deep node_modules paths never hit MAX_PATH."""
    abs_path = os.path.abspath(str(path))
    return abs_path if abs_path.startswith("\\\\?\\") else f"\\\\?\\{abs_path}"


def _strip_extended_prefix(path_str: str) -> str:
    if path_str.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path_str[8:]
    if path_str.startswith("\\\\?\\"):
        return path_str[4:]
    return path_str


def _resolves_inside(entry_path: str, root_norm: str) -> bool:
    try:
        resolved = os.path.normcase(_strip_extended_prefix(os.path.realpath(entry_path)))
        return os.path.commonpath([resolved, root_norm]) == root_norm
    except (OSError, ValueError):
        return False


def has_external_reparse_points(root: Path) -> bool:
    """Return True if any symlink or NTFS junction inside root resolves outside root."""
    root_norm = os.path.normcase(_strip_extended_prefix(os.path.realpath(str(root))))
    stack = [extended_win_path(root) if os.name == "nt" else str(root)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    p = Path(entry.path)
                    if is_reparse_or_junction(p):
                        if not _resolves_inside(entry.path, root_norm):
                            return True
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
        except OSError:
            continue
    return False
