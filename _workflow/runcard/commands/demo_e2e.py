"""`run-card demo-e2e` — video-recorded E2E demo & regression suites on `dev`."""
from __future__ import annotations

import argparse
import shlex
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from runcard.adapters.mac_ssh import (
    build_e2e_prep_cmd, build_metro_cmd, detect_local_lan_ip,
    kill_remote_metro, metro_port_for_repo, simulator_lock, ssh_run,
)
from runcard.adapters.runtime import build_e2e_command
from runcard.adapters.shell import stream
from runcard.commands.demo_pack import cmd_demo_pack, collect_merged_cards
from runcard.constants import (
    CardError, DEFAULT_DEMO_DAYS, DEFAULT_DEMO_MAX_SHOTS,
    REPO_ROOT, SCREENSHOT_EXTS, SUITES_DIR, VIDEO_EXTS,
)
from runcard.core.config import get_mac_builder_target, get_runtime_cfg
from runcard.core.demo_render import render_demo_e2e_summary
from runcard.core.suites import (
    DemoTrack, build_track_e2e_prompt, format_tracks_table,
    gap_cards_to_tracks, load_suites, select_tracks,
)
from runcard.core.verdict import parse_e2e_verdict


def _resolve_selected_tracks(
    args: argparse.Namespace, cfg: dict[str, Any], project_key: str,
    project_cfg: dict[str, Any], mac_repos: dict[str, str],
) -> list[DemoTrack]:
    if not any((args.suite, args.track, args.all, args.gaps)):
        raise CardError("Select tracks with --suite, --track, --all, or --gaps (run `run-card demo-e2e --list`).")
    selected: list[DemoTrack] = []
    if args.suite or args.track or args.all:
        selected.extend(select_tracks(
            load_suites(SUITES_DIR / project_key),
            suites=args.suite, track_ids=args.track, include_opt_in=args.include_opt_in,
        ))
    if args.gaps:
        since_date = args.since or (date.today() - timedelta(days=DEFAULT_DEMO_DAYS)).isoformat()
        cards = collect_merged_cards(cfg, project_cfg, since_date, all_authors=False, max_shots=DEFAULT_DEMO_MAX_SHOTS)
        selected.extend(gap_cards_to_tracks(cards, mac_repos))
    return selected


def _project_repo_metadata(project_cfg: dict[str, Any]) -> tuple[dict[str, str], list[tuple[str, Path]]]:
    branches: dict[str, str] = {}
    repo_dirs: list[tuple[str, Path]] = []
    for repo in project_cfg.get("repos") or []:
        name = repo.get("name")
        if not name:
            continue
        branches[name] = repo.get("integration_branch") or "dev"
        path = Path(repo["path"]) if repo.get("path") else None
        if path and path.exists():
            repo_dirs.append((name, path))
    return branches, repo_dirs


def _prepare_track_run(
    track: DemoTrack, args: argparse.Namespace, rt_cfg: dict[str, Any],
    *, branch: str, ssh_target: str, videos_root: Path, qa_accounts_path: Path,
    repo_dirs: list[tuple[str, Path]], metro_ports: dict[str, int],
) -> tuple[Path, Path, str, list[str], dict[str, str]]:
    ev_dir = videos_root / track.id
    p_file = ev_dir / "prompt.md"
    prompt = build_track_e2e_prompt(
        track, branch, ssh_target, args.device, ev_dir, f"{track.id}.mp4",
        qa_accounts_path=qa_accounts_path, repo_dirs=repo_dirs, metro_ports=metro_ports,
    )
    argv, env_ov = build_e2e_command(
        args.runtime, rt_cfg, p_file, repo_dirs, interactive=False, model=args.model, effort=args.effort
    )
    return ev_dir, p_file, prompt, argv, env_ov


def _sync_and_start_metro(
    unique_apps: list[str], app_branches: dict[str, str], mac_repos: dict[str, str],
    metro_ports: dict[str, int], ssh_target: str, device: str, skip_build: bool,
) -> int:
    local_ip = None if skip_build else detect_local_lan_ip(ssh_target)
    for app in unique_apps:
        br, port = app_branches.get(app, "dev"), metro_ports[app]
        if not skip_build:
            print(f"[demo-e2e] syncing & building {app}@{br} on '{device}'...")
            prep = build_e2e_prep_cmd(f"demo-{app}", mac_repos[app], br, device, local_ip=local_ip, metro_port=port)
            proc = ssh_run(ssh_target, prep, capture=False)
            if proc.returncode != 0:
                print(f"[demo-e2e] build failed for {app} (exit {proc.returncode})", file=sys.stderr)
                return proc.returncode
            kill_remote_metro(ssh_target, port=port)
        print(f"[demo-e2e] ensuring Metro for {app} on {ssh_target}:{port}...")
        metro_proc = ssh_run(ssh_target, build_metro_cmd(f"demo-{app}", mac_repos[app], port=port), capture=True)
        if metro_proc.returncode != 0:
            err = (metro_proc.stderr or metro_proc.stdout or "").strip()
            print(f"[demo-e2e] Metro start failed for {app} on :{port} (exit {metro_proc.returncode}): {err}", file=sys.stderr)
            return metro_proc.returncode
    return 0


def cmd_demo_e2e(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    project_key = args.project
    projects = cfg.get("projects") or {}
    if project_key not in projects:
        raise CardError(f"Unknown project '{project_key}'")
    project_cfg = projects[project_key]
    project_name = project_cfg.get("odoo_project_name") or project_key

    if args.list:
        print(format_tracks_table(load_suites(SUITES_DIR / project_key)))
        return 0

    ssh_target, mac_repos = get_mac_builder_target(cfg, host_override=args.host)
    rt_cfg = get_runtime_cfg(cfg, args.runtime)
    tracks = _resolve_selected_tracks(args, cfg, project_key, project_cfg, mac_repos)
    if not tracks:
        print("[demo-e2e] No matching tracks to run.")
        return 0

    unique_apps = list(dict.fromkeys(app for t in tracks for app in t.apps))
    unknown_apps = [a for a in unique_apps if a not in mac_repos]
    if unknown_apps:
        raise CardError(f"Track app(s) not in mac_builder.repos: {', '.join(unknown_apps)}")

    app_branches, repo_dirs = _project_repo_metadata(project_cfg)
    metro_ports = {app: metro_port_for_repo(app) for app in unique_apps}
    today = date.today().isoformat()
    state_dir = REPO_ROOT / "state" / project_key
    videos_root = state_dir / f"demo-{today}-videos"
    qa_accounts_path = state_dir / "qa-accounts.local.md"
    summary_path = state_dir / f"demo-{today}-e2e.md"

    print(
        f"[demo-e2e] project={project_key} tracks={len(tracks)} apps={','.join(unique_apps)} "
        f"simulator='{args.device}' target={ssh_target} runtime={args.runtime}"
    )

    if args.dry_run:
        for app in unique_apps:
            br = app_branches.get(app, "dev")
            if not args.skip_build:
                prep = build_e2e_prep_cmd(f"demo-{app}", mac_repos[app], br, args.device, metro_port=metro_ports[app])
                print(f"[dry-run] prep {app}@{br}: ssh {ssh_target} {shlex.quote(prep)}")
            print(f"[dry-run] metro {app} -> :{metro_ports[app]}")
        for track in tracks:
            _, p_file, prompt, argv, _ = _prepare_track_run(
                track, args, rt_cfg, branch=app_branches.get(track.apps[0], "dev"), ssh_target=ssh_target,
                videos_root=videos_root, qa_accounts_path=qa_accounts_path, repo_dirs=repo_dirs, metro_ports=metro_ports,
            )
            print(f"[dry-run] track={track.id} apps={','.join(track.apps)} prompt={p_file} ({len(prompt)} chars)")
            print(f"[dry-run]   agent: {' '.join(shlex.quote(a) for a in argv[:-1])} <prompt_file>")
        return 0

    rows: list[dict[str, Any]] = []
    with simulator_lock(args.device):
        prep_rc = _sync_and_start_metro(
            unique_apps, app_branches, mac_repos, metro_ports, ssh_target, args.device, args.skip_build
        )
        if prep_rc != 0:
            return prep_rc
        for track in tracks:
            ev_dir, p_file, prompt, argv, env_ov = _prepare_track_run(
                track, args, rt_cfg, branch=app_branches.get(track.apps[0], "dev"), ssh_target=ssh_target,
                videos_root=videos_root, qa_accounts_path=qa_accounts_path, repo_dirs=repo_dirs, metro_ports=metro_ports,
            )
            ev_dir.mkdir(parents=True, exist_ok=True)
            for old in ev_dir.iterdir():
                if old.is_file() and old.suffix.lower() in (VIDEO_EXTS | SCREENSHOT_EXTS):
                    old.unlink()
            p_file.write_text(prompt, encoding="utf-8")
            print(f"\n[demo-e2e] === track {track.id} ({track.suite}) ===")
            rc_code, captured = stream(argv, cwd=REPO_ROOT, env=env_ov)
            verdict, failed_step = parse_e2e_verdict(captured)
            (ev_dir / "output.md").write_text(captured, encoding="utf-8")
            (ev_dir / "verdict.txt").write_text(verdict, encoding="utf-8")
            vids = sum(1 for p in ev_dir.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS)
            shots = sum(1 for p in ev_dir.iterdir() if p.is_file() and p.suffix.lower() in SCREENSHOT_EXTS)
            if vids == 0:
                print(f"[demo-e2e] WARNING: 0 videos found for {track.id} in {ev_dir}", file=sys.stderr)
            rows.append({
                "suite": track.suite, "id": track.id, "verdict": verdict, "failed_step": failed_step,
                "videos": vids, "shots": shots, "evidence_dir": str(ev_dir), "rc": rc_code,
            })

    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(render_demo_e2e_summary(project_name, today, args.device, args.runtime, rows), encoding="utf-8")
    print(f"\n[demo-e2e] summary -> {summary_path}")
    cmd_demo_pack(argparse.Namespace(
        project=project_key, since=args.since, max_shots=None, all_authors=False, out=None, open=args.open
    ), cfg)
    return 0 if all(r["verdict"] == "PASS" and r["rc"] == 0 for r in rows) else 1
