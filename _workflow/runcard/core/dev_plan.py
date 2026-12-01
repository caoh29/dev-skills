"""Pure local dev service resolution, launch plan building, and Windows Terminal argv encoding."""
from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

from runcard.constants import CardError, DEV_SERVICES
from runcard.core.config import worktree_path


def resolve_dev_services(project: str, only_arg: str | None) -> list[str]:
    """Expand --only tokens (supporting aliases like 'backend' or 'all') into ordered unique service names."""
    spec = DEV_SERVICES[project]
    if not only_arg:
        return list(spec["default"])

    aliases = spec.get("aliases", {})
    valid = spec["services"]
    selected: list[str] = []
    for raw in only_arg.split(","):
        token = raw.strip().lower()
        if not token:
            continue
        expanded = aliases.get(token, [token])
        for name in expanded:
            if name not in valid:
                choices = sorted(set(valid) | set(aliases))
                raise CardError(f"Unknown service '{name}' for {project}. Valid: {', '.join(choices)}")
            if name not in selected:
                selected.append(name)
    if not selected:
        raise CardError(f"No services selected for {project}")
    return selected


def plan_dev_tabs(
    cfg: dict[str, Any],
    project: str,
    *,
    only_arg: str | None = None,
    branch: str | None = None,
    migrate: bool = False,
    no_docker: bool = False,
    port: int | None = None,
) -> tuple[list[Path], list[tuple[str, Path, str]], list[tuple[Path, Path]]]:
    """Compute (docker_dirs, tabs, worktrees_to_hydrate) without performing side effects."""
    services = resolve_dev_services(project, only_arg)
    proj_cfg = cfg["projects"][project]
    repo_paths = {r["name"]: Path(r["path"]) for r in proj_cfg["repos"]}

    docker_dirs: list[Path] = []
    tabs: list[tuple[str, Path, str]] = []
    to_hydrate: list[tuple[Path, Path]] = []
    for svc_name in services:
        svc = DEV_SERVICES[project]["services"][svc_name]
        main_base = repo_paths[svc["repo"]]
        base = main_base
        if branch:
            wt = worktree_path(cfg, branch, svc["repo"])
            if wt.exists():
                base = wt
                to_hydrate.append((main_base, wt))
        cwd = base / svc["subdir"] if svc["subdir"] else base

        if svc.get("docker") and not no_docker and cwd not in docker_dirs:
            docker_dirs.append(cwd)

        parts: list[str] = []
        if svc.get("venv"):
            parts.append(f". .\\{svc['venv']}")
        if migrate and svc.get("migrate"):
            parts.append(svc["migrate"])
        run_cmd = svc["cmd"]
        if port and "runserver" in run_cmd:
            run_cmd = re.sub(r"runserver(?:\s+\S+)?", f"runserver 0.0.0.0:{port}", run_cmd)
        parts.append(run_cmd)
        tabs.append((f"{project}:{svc_name}", cwd, "; ".join(parts)))

    return docker_dirs, tabs, to_hydrate


def encode_ps_command(ps_cmd: str) -> str:
    """UTF-16LE base64 for PowerShell -EncodedCommand (avoids wt.exe splitting on ';')."""
    return base64.b64encode(ps_cmd.encode("utf-16-le")).decode("ascii")


def build_wt_args(tabs: list[tuple[str, Path, str]]) -> list[str]:
    """Build Windows Terminal CLI args with EncodedCommand so ';' inside commands never splits tabs."""
    wt_args: list[str] = ["wt"]
    for idx, (title, cwd, ps_cmd) in enumerate(tabs):
        if idx > 0:
            wt_args.extend([";", "new-tab"])
        wt_args.extend(
            ["--title", title, "-d", str(cwd), "powershell", "-NoExit", "-EncodedCommand", encode_ps_command(ps_cmd)]
        )
    return wt_args
