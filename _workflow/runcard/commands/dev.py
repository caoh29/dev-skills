"""`run-card dev` — start local Docker services and Windows Terminal tabs."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from runcard.adapters.preflight import check_venv_django, find_listening_pids, kill_pids
from runcard.adapters.shell import launch_wt, run
from runcard.adapters.worktree import hydrate_worktree
from runcard.constants import CardError, DEFAULT_DJANGO_PORT, RUNSERVER_PORT_RE, VENV_ACTIVATE_RE
from runcard.core.dev_plan import plan_dev_tabs
from runcard.core.resolver import find_branch_for_card


def _run_dev_preflight(tabs: list[tuple[str, Path, str]], *, kill_port: bool = False) -> None:
    """Validate Django venv imports and TCP runserver port availability before opening tabs."""
    checked_venvs: set[tuple[Path, str]] = set()
    checked_ports: set[int] = set()

    for _title, cwd, ps_cmd in tabs:
        venv_match = VENV_ACTIVATE_RE.search(ps_cmd)
        if venv_match and "manage.py" in ps_cmd:
            key = (cwd, venv_match.group(1))
            if key not in checked_venvs:
                checked_venvs.add(key)
                ok, detail = check_venv_django(cwd, venv_match.group(1))
                if not ok:
                    raise CardError(detail)

        port_match = RUNSERVER_PORT_RE.search(ps_cmd)
        if port_match:
            port = int(port_match.group(1)) if port_match.group(1) else DEFAULT_DJANGO_PORT
            if port not in checked_ports:
                checked_ports.add(port)
                pids = find_listening_pids(port)
                if pids:
                    pid_list = ", ".join(str(p) for p in pids)
                    if kill_port:
                        kill_pids(pids)
                        print(f"[dev] killed PID(s) {pid_list} listening on :{port}")
                    else:
                        raise CardError(
                            f"Port :{port} is already in use by PID(s) {pid_list}. "
                            f"Pass --kill-port to terminate them or --port {port + 1} to run on another port."
                        )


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

    if args.dry_run:
        for d in docker_dirs:
            print(f"[dry-run] docker compose -f {d / 'docker-compose.yml'} up -d (cwd={d})")
        for title, cwd, ps_cmd in tabs:
            print(f"[dry-run] tab={title} cwd={cwd} cmd={ps_cmd}")
        return 0

    _run_dev_preflight(tabs, kill_port=bool(getattr(args, "kill_port", False)))

    for d in docker_dirs:
        print(f"[dev] docker compose up -d in {d}")
        run(["docker", "compose", "up", "-d"], cwd=d, capture=False)

    launch_wt(tabs)
    print(f"[dev] opened {len(tabs)} Windows Terminal tab(s) for {args.project}: {', '.join(t[0] for t in tabs)}")
    return 0
