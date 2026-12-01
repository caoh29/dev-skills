"""`run-card build` — run builder runtime, enforce RED-test quality gate, write report, open Draft PR."""
from __future__ import annotations

import argparse
import shlex
import sys
from typing import Any

from runcard.adapters.git_gate import check_worktree_gate, has_wip_in_worktrees, write_report
from runcard.adapters.github import create_pr, find_pr_url_by_head
from runcard.adapters.notify import send_notification
from runcard.adapters.runtime import build_runtime_command
from runcard.adapters.shell import git, run, stream
from runcard.adapters.worktree import ensure_worktree
from runcard.commands.check_pr import print_gate_results
from runcard.constants import CardError
from runcard.core.config import get_runtime_cfg, worktree_path
from runcard.core.formatting import format_pr_title
from runcard.core.prompts import build_resume_note
from runcard.core.resolver import derive_slug_from_prompt, resolve_card_branch_and_repos


def cmd_build(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    project_key, project_cfg, batch_dir, prompt_path, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="builder", project_arg=args.project
    )
    decision_path = batch_dir / "decisions" / f"{args.card_id}.md"
    if prompt_path.name.endswith("-builder.md") and not decision_path.exists():
        raise CardError(f"Missing decision record: {decision_path}. Run planner first.")

    runtime_name = args.runtime
    runtime_cfg = get_runtime_cfg(cfg, runtime_name)

    repo_wts = [
        (repo_cfg, ensure_worktree(repo_cfg, branch, worktree_path(cfg, branch, repo_cfg["name"]), dry_run=args.dry_run))
        for repo_cfg in target_repos
    ]
    primary_dir = repo_wts[0][1]
    extra_dirs = [wt for _, wt in repo_wts[1:]]

    branch_prefix = (project_cfg.get("branch_prefix") or "").strip()
    resume_note = (
        build_resume_note()
        if not args.dry_run and has_wip_in_worktrees(repo_wts, args.card_id, branch_prefix)
        else None
    )

    argv, env_overrides = build_runtime_command(
        runtime_name=runtime_name,
        runtime_cfg=runtime_cfg,
        prompt_file=prompt_path,
        primary_dir=primary_dir,
        extra_dirs=extra_dirs,
        interactive=args.interactive,
        resume_note=resume_note,
        model=args.model,
        effort=args.effort,
    )

    print(f"[build] card={args.card_id} branch={branch} prompt={prompt_path}")
    print(f"[build] cwd={primary_dir} cmd={' '.join(shlex.quote(a) for a in argv)}")
    if env_overrides:
        print(f"[build] env={env_overrides}")
    if args.dry_run:
        return 0

    captured = ""
    if args.interactive:
        proc = run(argv, cwd=primary_dir, env=env_overrides, check=False, capture=False)
        rc_code = proc.returncode
    else:
        rc_code, captured = stream(argv, cwd=primary_dir, env=env_overrides)
    if rc_code != 0:
        print(f"[build] runtime exited with code {rc_code}", file=sys.stderr)
        return rc_code

    results = [
        check_worktree_gate(repo_cfg["name"], wt, card_id=args.card_id, branch_prefix=branch_prefix)
        for repo_cfg, wt in repo_wts
    ]
    report_path = write_report(batch_dir, args.card_id, branch, runtime_name, results, captured)
    print(f"[build] report written to {report_path}")
    print_gate_results(results)

    if not all(r.passed for r in results):
        print("[build] Quality Gate FAILED. Not pushing or creating PRs.", file=sys.stderr)
        send_notification(
            f"run-card build {args.card_id}: GATE FAILED",
            f"Branch `{branch}` failed Quality Gate. See `{report_path}`",
            project=project_key,
        )
        return 1

    if args.no_pr:
        print("[build] --no-pr set; skipping push and Draft PR creation.")
        return 0

    slug = derive_slug_from_prompt(prompt_path, args.card_id)
    pr_title = format_pr_title(branch_prefix, args.card_id, slug)
    pr_body = f"Automated draft PR for `{branch}`.\n\n- Quality Gate: PASS\n- Report: `{report_path.name}`"

    for repo_cfg, wt in repo_wts:
        git(wt, "push", "-u", "origin", branch)
        existing_url = find_pr_url_by_head(wt, branch)
        if existing_url:
            print(f"[pr] {repo_cfg['name']}: already exists ({existing_url})")
            continue
        pr_proc = create_pr(
            wt, base=repo_cfg["pr_target"], head=branch, title=pr_title, body=pr_body, draft=True
        )
        if pr_proc.returncode != 0:
            print(f"[pr] {repo_cfg['name']}: failed: {pr_proc.stderr.strip()}", file=sys.stderr)
            return pr_proc.returncode
        print(f"[pr] {repo_cfg['name']}: created {pr_proc.stdout.strip()}")

    send_notification(
        f"run-card build {args.card_id}: PASS",
        f"Draft PR(s) ready on `{branch}`. Report: `{report_path}`",
        project=project_key,
    )
    return 0
