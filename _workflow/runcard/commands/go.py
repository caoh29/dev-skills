"""`run-card go` — single-terminal end-to-end card orchestrator."""
from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path
from typing import Any

from runcard.adapters.runtime import expand_runtime_env
from runcard.adapters.shell import run
from runcard.commands.build import cmd_build
from runcard.commands.e2e_heal import cmd_e2e
from runcard.commands.go_loop import run_interactive_loop
from runcard.commands.plan import cmd_plan
from runcard.constants import CardError, REPO_ROOT
from runcard.core.config import get_runtime_cfg
from runcard.core.documents import extract_e2e_scenario
from runcard.core.prompts import build_task_prompt_instruction
from runcard.core.resolver import resolve_card_branch_and_repos, try_find_prompt


def _launch_task_prompt(
    args: argparse.Namespace,
    cfg: dict[str, Any],
    prompts_root: Path,
) -> tuple[int, tuple[Path, Path] | None]:
    print(f"[go] no prompt found for card {args.card_id} under {prompts_root}; launching task-prompt first...")
    rt_cfg = get_runtime_cfg(cfg, args.plan_runtime)
    cmd = str(rt_cfg.get("cmd") or args.plan_runtime)
    env_overrides = expand_runtime_env(rt_cfg)
    tp_prompt = build_task_prompt_instruction(args.card_id)
    tp_argv = [cmd, tp_prompt] if cmd == "claude" else [cmd, "-i", tp_prompt]
    if args.dry_run:
        print(f"[dry-run] task-prompt: {' '.join(shlex.quote(a) for a in tp_argv)}")
        return 0, None
    tp_proc = run(tp_argv, cwd=REPO_ROOT, env=env_overrides, check=False, capture=False)
    if tp_proc.returncode != 0:
        return tp_proc.returncode, None
    found = try_find_prompt(prompts_root, args.card_id, role="any", project=args.project)
    if not found:
        raise CardError(f"task-prompt finished but no prompt file for card {args.card_id} was found under {prompts_root}")
    return 0, found


def cmd_go(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    """Single-terminal end-to-end card orchestrator: (task-prompt) -> plan -> build -> e2e/fix/ios -> ship -> dev smoke."""
    prompts_root = Path(cfg["prompts_root"])
    found = try_find_prompt(prompts_root, args.card_id, role="any", project=args.project)
    if not found:
        rc_tp, found = _launch_task_prompt(args, cfg, prompts_root)
        if rc_tp != 0 or found is None:
            return rc_tp

    batch_dir, _ = found
    planner_hit = try_find_prompt(prompts_root, args.card_id, role="planner", project=args.project)
    is_two_phase = planner_hit is not None and planner_hit[1].name.endswith("-planner.md")
    decision_path = batch_dir / "decisions" / f"{args.card_id}.md"

    if is_two_phase:
        run_plan = True
        if decision_path.exists() and not args.dry_run:
            if args.auto:
                run_plan = False
                print(f"[go] {decision_path} already exists; skipping planner.")
            else:
                ans = input(f"[go] {decision_path} already exists. Re-run planner? [y/N]: ").strip().lower()
                run_plan = ans in ("y", "yes")
        if run_plan:
            rc_plan = cmd_plan(
                argparse.Namespace(
                    card_id=args.card_id, project=args.project, runtime=args.plan_runtime,
                    model=args.plan_model, effort=args.plan_effort, repos=args.repos,
                    herdr=args.herdr, dry_run=args.dry_run,
                ),
                cfg,
            )
            if rc_plan != 0:
                return rc_plan
            if not args.dry_run and not decision_path.exists():
                print(f"[go] stopped: {decision_path} was not created during planning.", file=sys.stderr)
                return 1
    else:
        print(f"[go] card {args.card_id} is a single-prompt card (XS/S); going straight to build.")

    if not args.dry_run and not args.auto:
        ans = input(f"[go] Launch builder for card {args.card_id} ({args.build_runtime})? [Y/n]: ").strip().lower()
        if ans in ("n", "no"):
            print(f"[go] paused before build. Run `run-card build {args.card_id}` when ready.")
            return 0

    interactive_mode = not args.headless
    rc_build = cmd_build(
        argparse.Namespace(
            card_id=args.card_id, project=args.project, runtime=args.build_runtime,
            model=args.build_model, effort=args.build_effort, interactive=interactive_mode,
            no_pr=args.no_pr, dry_run=args.dry_run,
        ),
        cfg,
    )
    if rc_build != 0 and not args.dry_run:
        print(f"[go] build exited with code {rc_build} (you can still fix/pr/e2e below).")

    _, _, _, _, _, _, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project, repos_arg=args.repos
    )
    mac_repos = (cfg.get("mac_builder") or {}).get("repos") or {}
    mobile_repos = [r["name"] for r in target_repos if r["name"] in mac_repos]
    e2e_rt = args.e2e_runtime or args.build_runtime
    e2e_model = args.e2e_model or args.build_model
    e2e_effort = args.e2e_effort or args.build_effort

    def _run_all_e2e(skip_build: bool = False) -> int:
        if not mobile_repos:
            print(f"[go] card {args.card_id} touches no mobile repos; skipping mobile E2E.")
            return 0
        if not extract_e2e_scenario(decision_path):
            print(f"[go] no `## E2E scenario` in {decision_path}; skipping mobile E2E.")
            return 0
        for m_repo in mobile_repos:
            rc_e = cmd_e2e(
                argparse.Namespace(
                    card_id=args.card_id, project=args.project, repo=m_repo, host=None,
                    device=args.device, runtime=e2e_rt, model=e2e_model, effort=e2e_effort,
                    scenario=None, skip_build=skip_build, interactive=interactive_mode,
                    max_heal=args.max_heal, dry_run=args.dry_run,
                ),
                cfg,
            )
            if rc_e != 0:
                return rc_e
        return 0

    if args.with_e2e:
        _run_all_e2e(skip_build=False)

    if args.dry_run:
        print("[dry-run] interactive lifecycle loop: [f] fix | [e] e2e | [p] pr | [i] ios | [s] ship + dev smoke | [q] quit")
        return 0

    return run_interactive_loop(args, cfg, target_repos, mobile_repos, interactive_mode, _run_all_e2e)
