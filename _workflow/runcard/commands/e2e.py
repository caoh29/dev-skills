"""Single-pass mobile E2E runner on the Mac iOS Simulator."""
from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path
from typing import Any

from runcard.adapters.mac_ssh import (
    build_e2e_prep_cmd,
    build_metro_cmd,
    detect_local_lan_ip,
    metro_port_for_repo,
    ssh_run,
)
from runcard.adapters.runtime import build_e2e_command
from runcard.adapters.shell import run, stream
from runcard.constants import CardError, REPO_ROOT, SCREENSHOT_EXTS
from runcard.core.config import get_mac_builder_target, get_runtime_cfg
from runcard.core.documents import extract_e2e_scenario
from runcard.core.formatting import format_e2e_report
from runcard.core.mobile import resolve_e2e_repo_dirs, resolve_ios_repos
from runcard.core.prompts import build_e2e_prompt
from runcard.core.resolver import resolve_card_branch_and_repos
from runcard.core.verdict import parse_e2e_review, parse_e2e_verdict


def cmd_e2e_once(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    ssh_target, mac_repos = get_mac_builder_target(cfg, host_override=args.host)

    project_key, project_cfg, batch_dir, _, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project
    )
    selected_repos = resolve_ios_repos(mac_repos, [r["name"] for r in target_repos], args.repo)
    repo_name = selected_repos[0]
    remote_dir = mac_repos[repo_name]
    repo_dirs = resolve_e2e_repo_dirs(cfg, project_cfg, branch, target_repos)

    decision_path = batch_dir / "decisions" / f"{args.card_id}.md"
    scenario = (args.scenario or "").strip() or extract_e2e_scenario(decision_path)
    if not scenario:
        raise CardError(
            f"No E2E scenario found in {decision_path}. Pass --scenario '...' or add `## E2E scenario` to the decision record."
        )

    runtime_name = args.runtime
    rt_cfg = get_runtime_cfg(cfg, runtime_name)

    evidence_dir = batch_dir / "reports" / f"{args.card_id}-e2e"
    notes_path = batch_dir / "reports" / f"{args.card_id}-notes.md"
    prompt_file = batch_dir / "reports" / f"{args.card_id}-e2e-prompt.md"
    qa_accounts_path = REPO_ROOT / "state" / project_key / "qa-accounts.local.md"

    metro_port = metro_port_for_repo(repo_name)
    local_ip = detect_local_lan_ip(ssh_target)
    prep_cmd = build_e2e_prep_cmd(
        args.card_id, remote_dir, branch, args.device, local_ip=local_ip, metro_port=metro_port
    )
    metro_cmd = build_metro_cmd(args.card_id, remote_dir, port=metro_port)
    e2e_prompt = build_e2e_prompt(
        args.card_id,
        branch,
        repo_name,
        ssh_target,
        args.device,
        scenario,
        evidence_dir,
        qa_accounts_path=qa_accounts_path,
        notes_path=notes_path,
        repo_dirs=repo_dirs,
        metro_port=metro_port,
    )
    agent_argv, env_overrides = build_e2e_command(
        runtime_name,
        rt_cfg,
        prompt_file,
        repo_dirs,
        interactive=args.interactive,
        model=args.model,
        effort=args.effort,
    )

    print(f"[e2e] card={args.card_id} repo={repo_name} simulator='{args.device}' target={ssh_target} runtime={runtime_name}")
    if args.dry_run:
        if not args.skip_build:
            print(f"[dry-run] prep: ssh {ssh_target} {shlex.quote(prep_cmd)}")
        print(f"[dry-run] prompt -> {prompt_file} ({len(e2e_prompt)} chars)")
        print(f"[dry-run] agent: {' '.join(shlex.quote(a) for a in agent_argv[:-1])} <e2e_prompt>")
        print(f"[dry-run] evidence -> {evidence_dir}")
        return 0

    if not args.skip_build:
        print(f"[e2e] booting simulator '{args.device}', syncing {branch}, and building {repo_name}...")
        prep_proc = ssh_run(ssh_target, prep_cmd, capture=False)
        if prep_proc.returncode != 0:
            print(f"[e2e] simulator build failed (exit {prep_proc.returncode})", file=sys.stderr)
            return prep_proc.returncode

    print(f"[e2e] ensuring Metro bundler is running on {ssh_target}:{metro_port}...")
    ssh_run(ssh_target, metro_cmd, capture=True)
    print(f"[e2e] launching QA agent ({runtime_name}, mode={'interactive' if args.interactive else 'headless'})...")

    evidence_dir.mkdir(parents=True, exist_ok=True)
    prompt_file.parent.mkdir(parents=True, exist_ok=True)
    prompt_file.write_text(e2e_prompt, encoding="utf-8")
    if args.interactive:
        proc = run(agent_argv, cwd=REPO_ROOT, env=env_overrides, check=False, capture=False)
        return proc.returncode

    rc_code, captured = stream(agent_argv, cwd=REPO_ROOT, env=env_overrides)

    screenshots = sorted(
        p.name for p in evidence_dir.iterdir() if p.is_file() and p.suffix.lower() in SCREENSHOT_EXTS
    )
    if screenshots:
        print(f"[e2e] screenshots captured: {len(screenshots)} -> {evidence_dir}")
    else:
        print(f"[e2e] WARNING: 0 screenshots found in {evidence_dir}", file=sys.stderr)

    review = parse_e2e_review(captured)
    if review["follow_ups"]:
        print(f"[e2e] suggested follow-ups ({len(review['follow_ups'])}): {'; '.join(review['follow_ups'])}")
    if review["leftovers"]:
        print(f"[e2e] QA leftovers ({len(review['leftovers'])}): {'; '.join(review['leftovers'])}")

    report_file = batch_dir / "reports" / f"{args.card_id}-e2e.md"
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text(
        format_e2e_report(
            args.card_id,
            repo_name,
            args.device,
            runtime_name,
            evidence_dir,
            captured,
            screenshots=screenshots,
            follow_ups=review["follow_ups"],
            leftovers=review["leftovers"],
        ),
        encoding="utf-8",
    )
    print(f"[e2e] report written to {report_file}")
    return rc_code


def run_e2e_single_with_verdict(
    args: argparse.Namespace,
    cfg: dict[str, Any],
    notes_path: Path,
    report_file: Path,
) -> tuple[int, str, str]:
    """Run one E2E pass and extract (rc, verdict, failed_step) from report/notes."""
    rc_code = cmd_e2e_once(args, cfg)
    text = ""
    if notes_path.exists():
        text += notes_path.read_text(encoding="utf-8", errors="replace") + "\n"
    if report_file.exists():
        text += report_file.read_text(encoding="utf-8", errors="replace")
    verdict, failed_step = parse_e2e_verdict(text)
    return rc_code, verdict, failed_step
