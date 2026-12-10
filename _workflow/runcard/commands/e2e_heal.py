"""`run-card e2e` — mobile E2E QA orchestrator with convergent self-healing loop."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from runcard.adapters.git_gate import check_worktree_gate
from runcard.adapters.mac_ssh import (
    kill_remote_metro,
    metro_port_for_repo,
    pull_remote_branch,
    simulator_lock,
)
from runcard.adapters.notify import send_notification
from runcard.adapters.shell import git
from runcard.commands.e2e import cmd_e2e_once, run_e2e_single_with_verdict
from runcard.commands.fix import cmd_fix
from runcard.core.config import worktree_path
from runcard.core.mobile import resolve_ios_repos
from runcard.core.prompts import build_heal_feedback
from runcard.core.resolver import resolve_card_branch_and_repos
from runcard.core.verdict import decide_heal_action


def _run_product_heal(
    args: argparse.Namespace,
    cfg: dict[str, Any],
    *,
    project_key: str,
    branch: str,
    branch_prefix: str,
    target_repos: list[dict[str, Any]],
    notes_path: Path,
    ssh_target: str,
    mac_repos: dict[str, str],
    attempt: int,
    max_heal: int,
    failed_step: str,
) -> int | None:
    """Run one fix + RED-tamper/progress guard + remote pull. Returns exit code on abort, else None."""
    wts = [worktree_path(cfg, branch, r["name"]) for r in target_repos]
    before_shas = {
        r["name"]: git(wt if wt.exists() else Path(r["path"]), "rev-parse", "HEAD", check=False).stdout.strip()
        for r, wt in zip(target_repos, wts)
    }
    fix_args = argparse.Namespace(
        card_id=args.card_id,
        feedback=build_heal_feedback(attempt, max_heal, failed_step, notes_path),
        project=args.project,
        repos=None,
        runtime=args.runtime,
        model=args.model,
        effort=args.effort,
        interactive=args.interactive,
        herdr=False,
        no_push=False,
        dry_run=False,
    )
    rc_fix = cmd_fix(fix_args, cfg)
    if rc_fix != 0:
        print(f"[heal] fix exited with code {rc_fix}; stopping self-heal.", file=sys.stderr)
        send_notification(f"run-card e2e {args.card_id}: HEAL STOPPED", f"fix exited {rc_fix}.", project=project_key)
        return rc_fix

    progressed = False
    for r, wt in zip(target_repos, wts):
        gdir = wt if wt.exists() else Path(r["path"])
        after_sha = git(gdir, "rev-parse", "HEAD", check=False).stdout.strip()
        if after_sha and after_sha != before_shas.get(r["name"]):
            progressed = True
        gate = check_worktree_gate(r["name"], gdir, card_id=args.card_id, branch_prefix=branch_prefix)
        if gate.modified_red_files:
            print(f"[heal] aborted: fix modified RED test files in {r['name']}: {gate.modified_red_files}", file=sys.stderr)
            send_notification(
                f"run-card e2e {args.card_id}: RED TAMPERED",
                f"fix modified RED files in {r['name']}.",
                project=project_key,
            )
            return 1

    if not progressed:
        print("[heal] aborted: fix produced no new commits (no convergence).", file=sys.stderr)
        send_notification(f"run-card e2e {args.card_id}: NO PROGRESS", "fix produced no new commits.", project=project_key)
        return 1

    sel_repo = resolve_ios_repos(mac_repos, [r["name"] for r in target_repos], args.repo)[0]
    pull_remote_branch(ssh_target, mac_repos[sel_repo], branch)
    return None


def cmd_e2e(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    """Run mobile E2E QA with optional convergent self-healing loop (--max-heal N)."""
    max_heal = getattr(args, "max_heal", 0) or 0
    if args.dry_run:
        return cmd_e2e_once(args, cfg)
    if max_heal <= 0:
        with simulator_lock(args.device):
            rc_code = cmd_e2e_once(args, cfg)
            send_notification(
                f"run-card e2e {args.card_id}: {'DONE' if rc_code == 0 else 'EXIT ' + str(rc_code)}",
                f"Simulator '{args.device}' finished.",
            )
            return rc_code

    project_key, project_cfg, batch_dir, _, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project
    )
    branch_prefix = (project_cfg.get("branch_prefix") or "").strip()
    notes_path = batch_dir / "reports" / f"{args.card_id}-notes.md"
    report_file = batch_dir / "reports" / f"{args.card_id}-e2e.md"

    mac_cfg = cfg.get("mac_builder") or {}
    mac_repos: dict[str, str] = mac_cfg.get("repos") or {}
    ssh_target = f"{mac_cfg.get('user')}@{args.host or mac_cfg.get('host')}"

    prev_failed_step: str | None = None
    with simulator_lock(args.device):
        for attempt in range(max_heal + 1):
            if attempt > 0:
                print(f"\n[heal] E2E retry {attempt}/{max_heal} for card {args.card_id}...")
            run_args = argparse.Namespace(**vars(args))
            if attempt > 0:
                run_args.skip_build = True
            rc_code, verdict, failed_step = run_e2e_single_with_verdict(run_args, cfg, notes_path, report_file)
            action, reason = decide_heal_action(verdict, failed_step, prev_failed_step, attempt, max_heal)
            print(f"[heal] attempt={attempt} verdict={verdict} failed_step='{failed_step or 'none'}' -> {action} ({reason})")

            if action == "done":
                send_notification(
                    f"run-card e2e {args.card_id}: PASS",
                    f"Passed on attempt {attempt} (`{args.device}`). Ready for `!ship {args.card_id}`.",
                    project=project_key,
                )
                return 0
            if action == "stop":
                send_notification(
                    f"run-card e2e {args.card_id}: {verdict}",
                    f"Stopped: {reason}. Notes: `{notes_path}`",
                    project=project_key,
                )
                return rc_code if rc_code != 0 else 1

            if action == "heal_env":
                sel_repo = resolve_ios_repos(mac_repos, [r["name"] for r in target_repos], args.repo)[0]
                kill_remote_metro(ssh_target, port=metro_port_for_repo(sel_repo))
                continue

            if action == "heal_product":
                prev_failed_step = failed_step or prev_failed_step
                abort_rc = _run_product_heal(
                    args,
                    cfg,
                    project_key=project_key,
                    branch=branch,
                    branch_prefix=branch_prefix,
                    target_repos=target_repos,
                    notes_path=notes_path,
                    ssh_target=ssh_target,
                    mac_repos=mac_repos,
                    attempt=attempt,
                    max_heal=max_heal,
                    failed_step=failed_step,
                )
                if abort_rc is not None:
                    return abort_rc

    return 1
