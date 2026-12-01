"""Pure mobile / iOS change classification and target repo resolution."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from runcard.constants import CardError
from runcard.core.config import worktree_path


def classify_ios_changes(changed_files: list[str], force_native: bool = False) -> str:
    """Classify iOS build action from git diff --name-only paths."""
    if force_native:
        return "native"

    normalized = [f.strip().replace("\\", "/").lstrip("./") for f in changed_files if f.strip()]
    for f in normalized:
        if (
            f == "app.json"
            or f.startswith("app.config.")
            or f == "eas.json"
            or f.startswith("ios/")
            or f.startswith("plugins/")
        ):
            return "native"

    for f in normalized:
        if f in ("package.json", "pnpm-lock.yaml"):
            return "install"

    return "reload"


def resolve_ios_repos(mac_repos: dict[str, str], card_repos: list[str], repo_arg: str | None) -> list[str]:
    """Resolve one or more target mobile repos from --repo (comma-separated) or card repos."""
    if repo_arg:
        selected: list[str] = []
        for raw in repo_arg.split(","):
            name = raw.strip()
            if not name:
                continue
            if name not in mac_repos:
                raise CardError(f"Repo '{name}' is not in mac_builder.repos: {', '.join(mac_repos)}")
            if name not in selected:
                selected.append(name)
        if not selected:
            raise CardError("No mobile repo specified")
        return selected

    mobile_matches = [r for r in card_repos if r in mac_repos]
    if mobile_matches:
        return mobile_matches
    raise CardError(
        f"No mobile repo inferred from card repos ({card_repos}). "
        f"Pass --repo ({', '.join(mac_repos)})."
    )


def resolve_e2e_repo_dirs(
    cfg: dict[str, Any],
    project_cfg: dict[str, Any],
    branch: str,
    target_repos: list[dict[str, Any]],
) -> list[tuple[str, Path]]:
    """Return existing local repo dirs for E2E (card repos + project backend, preferring worktrees)."""
    seen: set[str] = set()
    candidates: list[dict[str, Any]] = []
    for r in target_repos:
        name = r.get("name")
        if name and name not in seen:
            seen.add(name)
            candidates.append(r)
    for r in project_cfg.get("repos") or []:
        name = r.get("name")
        if r.get("kind") == "backend" and name and name not in seen:
            seen.add(name)
            candidates.append(r)

    resolved: list[tuple[str, Path]] = []
    for r in candidates:
        wt = worktree_path(cfg, branch, r["name"])
        if wt.exists():
            resolved.append((r["name"], wt))
        elif r.get("path"):
            p = Path(r["path"])
            if p.exists():
                resolved.append((r["name"], p))
    return resolved
