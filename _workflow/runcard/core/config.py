"""Pure YAML config loading, project inference, and config/path lookups."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from runcard.constants import CardError, DEFAULT_CONFIG, DEFAULT_WIKI_ROOT, PROJECT_PREFIXES


def load_config(path: Path | str = DEFAULT_CONFIG) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def infer_project(batch_name: str, explicit: str | None = None) -> str:
    if explicit:
        return explicit
    lower = batch_name.lower()
    for prefix, proj in PROJECT_PREFIXES:
        if lower.startswith(prefix):
            return proj
    raise CardError(f"Cannot infer project from batch folder '{batch_name}'; pass --project.")


def worktree_path(cfg: dict[str, Any], branch: str, repo_name: str) -> Path:
    return Path(cfg["worktrees_root"]) / branch / repo_name


def wiki_root(cfg: dict[str, Any]) -> Path:
    env = os.environ.get("LLM_WIKI")
    return Path(env) if env else Path(cfg.get("wiki_root_default", DEFAULT_WIKI_ROOT))


def get_runtime_cfg(cfg: dict[str, Any], runtime_name: str) -> dict[str, Any]:
    runtimes = cfg.get("runtimes") or {}
    if runtime_name not in runtimes:
        raise CardError(f"Unknown runtime '{runtime_name}'")
    return runtimes[runtime_name]


def get_mac_builder_target(
    cfg: dict[str, Any],
    host_override: str | None = None,
) -> tuple[str, dict[str, str]]:
    """Return (ssh_target, mac_repos) or raise CardError if Mac builder config is incomplete."""
    mac_cfg = cfg.get("mac_builder") or {}
    mac_repos: dict[str, str] = mac_cfg.get("repos") or {}
    user = mac_cfg.get("user")
    host = host_override or mac_cfg.get("host")
    if not user or not host:
        raise CardError("mac_builder.user and mac_builder.host must be configured in projects.yaml")
    return f"{user}@{host}", mac_repos
