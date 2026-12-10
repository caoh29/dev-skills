"""Argparse subcommand registration for `run-card`."""
from __future__ import annotations

import argparse
from pathlib import Path

from runcard.constants import (
    DEFAULT_CONFIG,
    DEFAULT_ODOO_STAGE,
    DEFAULT_SIMULATOR,
    E2E_RUNTIME_CHOICES,
    EFFORT_CHOICES,
    PLAN_RUNTIME_CHOICES,
    PROJECT_CHOICES,
    RUNTIME_CHOICES,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run-card", description="Run planner/builder cards in isolated worktrees.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="Path to projects.yaml")
    sub = parser.add_subparsers(dest="command", required=True)

    p_go = sub.add_parser("go", help="Single-terminal end-to-end card orchestrator: (task-prompt) -> plan -> build -> e2e/fix/ios -> ship -> dev smoke.")
    p_go.add_argument("card_id")
    p_go.add_argument("--project", choices=PROJECT_CHOICES)
    p_go.add_argument("--repos", help="Comma-separated repo names")
    p_go.add_argument("--plan-runtime", default="claude-max", choices=PLAN_RUNTIME_CHOICES)
    p_go.add_argument("--plan-model", help="Model override for planner")
    p_go.add_argument("--plan-effort", choices=EFFORT_CHOICES)
    p_go.add_argument("--build-runtime", default="claude-max", choices=RUNTIME_CHOICES)
    p_go.add_argument("--build-model", help="Model override for builder")
    p_go.add_argument("--build-effort", choices=EFFORT_CHOICES)
    p_go.add_argument("--e2e-runtime", choices=RUNTIME_CHOICES, help="Runtime override for E2E (defaults to --build-runtime)")
    p_go.add_argument("--e2e-model", help="Model override for E2E (defaults to --build-model)")
    p_go.add_argument("--e2e-effort", choices=EFFORT_CHOICES, help="Effort override for E2E")
    p_go.add_argument("--headless", action="store_true", help="Run builder and E2E headless instead of interactive TUI")
    p_go.add_argument("--auto", action="store_true", help="Do not pause between plan and build")
    p_go.add_argument("--with-e2e", action="store_true", help="Run automated Mac Simulator E2E after build")
    p_go.add_argument("--max-heal", type=int, default=2, help="Max convergent e2e->fix self-heal rounds (default: 2, 0 to disable)")
    p_go.add_argument("--device", default=DEFAULT_SIMULATOR, help="iOS Simulator name for --with-e2e")
    p_go.add_argument("--herdr", action="store_true")
    p_go.add_argument("--no-pr", action="store_true")
    p_go.add_argument("--dry-run", action="store_true")

    p_e2e = sub.add_parser("e2e", help="Run automated mobile E2E QA via agent-device on the Mac iOS Simulator.")
    p_e2e.add_argument("card_id")
    p_e2e.add_argument("--project", choices=PROJECT_CHOICES)
    p_e2e.add_argument("--repo", help="Mobile repo (customer-expo, reckn-host-app, 888buyer-frontend)")
    p_e2e.add_argument("--host", help="Override Mac host/IP")
    p_e2e.add_argument("--device", default=DEFAULT_SIMULATOR, help=f"iOS Simulator device name (default: {DEFAULT_SIMULATOR})")
    p_e2e.add_argument("--runtime", default="agy", choices=E2E_RUNTIME_CHOICES)
    p_e2e.add_argument("--model", help="Override model for QA agent")
    p_e2e.add_argument("--effort", choices=EFFORT_CHOICES)
    p_e2e.add_argument("--scenario", help="Override E2E scenario instead of reading decisions/<id>.md")
    p_e2e.add_argument("--skip-build", action="store_true", help="Skip Simulator sync/build (app already running)")
    p_e2e.add_argument("--max-heal", type=int, default=0, help="Max convergent e2e->fix self-heal rounds (default: 0)")
    p_e2e.add_argument("--interactive", action="store_true", help="Run QA agent in interactive TUI")
    p_e2e.add_argument("--dry-run", action="store_true")

    p_plan = sub.add_parser("plan", help="Prepare worktree(s) and launch interactive planner.")
    p_plan.add_argument("card_id")
    p_plan.add_argument("--project", choices=PROJECT_CHOICES)
    p_plan.add_argument("--runtime", default="claude-max", choices=PLAN_RUNTIME_CHOICES)
    p_plan.add_argument("--model", help="Override model (e.g. opus, sonnet, or provider/model#variant for opencode)")
    p_plan.add_argument("--effort", choices=EFFORT_CHOICES, help="Reasoning effort (claude/agy)")
    p_plan.add_argument("--repos", help="Comma-separated repo names")
    p_plan.add_argument("--herdr", action="store_true", help="Launch via herdr if available")
    p_plan.add_argument("--dry-run", action="store_true")

    p_build = sub.add_parser("build", help="Run builder, enforce quality gate, write report, open Draft PR.")
    p_build.add_argument("card_id")
    p_build.add_argument("--project", choices=PROJECT_CHOICES)
    p_build.add_argument("--runtime", default="agy", choices=RUNTIME_CHOICES)
    p_build.add_argument("--model", help="Override model (e.g. sonnet, opus, or provider/model#variant for opencode)")
    p_build.add_argument("--effort", choices=EFFORT_CHOICES, help="Reasoning effort (claude/agy)")
    p_build.add_argument("--interactive", action="store_true")
    p_build.add_argument("--no-pr", action="store_true")
    p_build.add_argument("--dry-run", action="store_true")

    p_check = sub.add_parser("check", help="Run the quality gate read-only.")
    p_check.add_argument("card_id")
    p_check.add_argument("--project", choices=PROJECT_CHOICES)

    p_ios = sub.add_parser("ios", help="Sync branch on Mac builder and run minimal iOS build action.")
    p_ios.add_argument("card_id")
    p_ios.add_argument("--repo", help="Comma-separated mobile repo(s): customer-expo, reckn-host-app, 888buyer-frontend")
    p_ios.add_argument("--host", help="Override Mac host/IP")
    p_ios.add_argument("--force-native", action="store_true")
    p_ios.add_argument("--no-launch", action="store_true", help="Skip interactive `pnpm ios` (sync/install/prebuild only)")
    p_ios.add_argument("--inline", action="store_true", help="Run in current terminal instead of opening Windows Terminal tab(s)")
    p_ios.add_argument("--dry-run", action="store_true")

    p_dev = sub.add_parser("dev", help="Start local Docker + Windows Terminal tabs for selected services.")
    p_dev.add_argument("project", choices=PROJECT_CHOICES)
    p_dev.add_argument(
        "--only",
        help="Comma-separated services or aliases (e.g. reckn: api,worker,beat,dashboard,backend,all; nomina: backend,frontend,all; buyer: backend,web,all)",
    )
    p_dev.add_argument("--card", help="Optional card ID to run from its worktree when present")
    p_dev.add_argument("--port", type=int, help="Override Django runserver port (e.g. 8001 for parallel cards)")
    p_dev.add_argument("--kill-port", action="store_true", help="Terminate any process listening on the runserver port before starting")
    p_dev.add_argument("--migrate", action="store_true", help="Run manage.py migrate before runserver")
    p_dev.add_argument("--no-docker", action="store_true", help="Skip docker compose up -d")
    p_dev.add_argument("--dry-run", action="store_true")

    p_fix = sub.add_parser("fix", help="Iterate on QA feedback in the card worktree and push updates to the Draft PR.")
    p_fix.add_argument("card_id")
    p_fix.add_argument("feedback", nargs="?", help="Optional QA feedback (omit to open an interactive session)")
    p_fix.add_argument("--project", choices=PROJECT_CHOICES)
    p_fix.add_argument("--repos", help="Comma-separated repo names")
    p_fix.add_argument("--runtime", default="agy", choices=E2E_RUNTIME_CHOICES)
    p_fix.add_argument("--model", help="Override model (e.g. sonnet, opus, or provider/model#variant for opencode)")
    p_fix.add_argument("--effort", choices=EFFORT_CHOICES, help="Reasoning effort (claude/agy)")
    p_fix.add_argument("--interactive", action="store_true", help="Force interactive session even with feedback")
    p_fix.add_argument("--herdr", action="store_true", help="Launch via herdr if available")
    p_fix.add_argument("--no-push", action="store_true", help="Do not auto-push after headless fix")
    p_fix.add_argument("--dry-run", action="store_true")

    p_pr = sub.add_parser("pr", help="Push existing card branch(es) and open Draft PR(s) without re-running builder.")
    p_pr.add_argument("card_id")
    p_pr.add_argument("--project", choices=PROJECT_CHOICES)
    p_pr.add_argument("--repos", help="Comma-separated repo names")
    p_pr.add_argument("--ready", action="store_true", help="Open PRs as ready instead of Draft")
    p_pr.add_argument("--dry-run", action="store_true")

    p_ship = sub.add_parser("ship", help="Verify PR checks, merge PRs, pull local integration, update Odoo, save Engram, clean worktrees.")
    p_ship.add_argument("card_id")
    p_ship.add_argument("--project", choices=PROJECT_CHOICES)
    p_ship.add_argument("--repos", help="Comma-separated repo names")
    p_ship.add_argument("--stage", default=DEFAULT_ODOO_STAGE, help=f"Target Odoo stage (default: {DEFAULT_ODOO_STAGE})")
    p_ship.add_argument("--note", help="Override Odoo chatter note text")
    p_ship.add_argument("--skip-checks", action="store_true", help="Allow merge even if checks are pending/failing")
    p_ship.add_argument("--allow-partial", action="store_true", help="Allow shipping a multi-repo card with missing PR(s)")
    p_ship.add_argument("--allow-no-pr", action="store_true", help="Allow shipping even if no PRs exist for the branch")
    p_ship.add_argument("--no-odoo", action="store_true", help="Skip Odoo chatter + stage move")
    p_ship.add_argument("--no-engram", action="store_true", help="Skip Engram save")
    p_ship.add_argument("--keep-worktrees", action="store_true", help="Do not clean worktrees after shipping")
    p_ship.add_argument("--yes", action="store_true", help="Skip interactive confirmation prompt")
    p_ship.add_argument("--dry-run", action="store_true")

    p_status = sub.add_parser("status", help="Show a live table of active worktrees, commits ahead, PRs, and CI checks.")
    p_status.add_argument("--no-pr", action="store_true", help="Skip GitHub PR/check lookups (local git only)")

    p_rel = sub.add_parser("release-check", help="Run read-only Reck'N release preflight (staging or prod).")
    p_rel.add_argument("--target", default="staging", choices=["staging", "prod"])
    p_rel.add_argument("--no-fetch", action="store_true")

    p_clean = sub.add_parser("clean", help="Remove card worktree(s) or sweep merged/orphaned worktrees.")
    p_clean.add_argument("card_id", nargs="?", help="Card ID to clean (omit when passing --merged)")
    p_clean.add_argument("--merged", action="store_true", help="Remove merged worktrees and orphaned dirs under worktrees_root")
    p_clean.add_argument("--force", action="store_true", help="Also remove dirty worktrees")
    p_clean.add_argument("--dry-run", action="store_true")

    p_demo = sub.add_parser("demo-pack", help="Generate weekly Friday demo script (MD + HTML gallery) from merged PRs.")
    p_demo.add_argument("--project", default="reckn", choices=PROJECT_CHOICES)
    p_demo.add_argument("--since", help="Start date YYYY-MM-DD (default: 7 days ago)")
    p_demo.add_argument("--max-shots", type=int, help="Max E2E screenshots per card (default: 4)")
    p_demo.add_argument("--all-authors", action="store_true", help="Include teammates' merged PRs too")
    p_demo.add_argument("--out", help="Optional output directory (default: state/<project>)")
    p_demo.add_argument("--open", action="store_true", help="Open the HTML demo deck in your browser")

    p_de2e = sub.add_parser("demo-e2e", help="Run video-recorded E2E demo/regression suites on dev and embed into demo-pack.")
    p_de2e.add_argument("--project", default="reckn", choices=PROJECT_CHOICES)
    p_de2e.add_argument("--list", action="store_true", help="List available demo-E2E suites and tracks")
    p_de2e.add_argument("--suite", help="Comma-separated suite names (e.g. pos,events)")
    p_de2e.add_argument("--track", help="Comma-separated track IDs")
    p_de2e.add_argument("--all", action="store_true", help="Run all non-opt-in suites")
    p_de2e.add_argument("--include-opt-in", action="store_true", help="Include opt-in tracks (e.g. disposable Brand smoke)")
    p_de2e.add_argument("--gaps", action="store_true", help="Also run weekly demo-pack mobile cards with 0 E2E screenshots")
    p_de2e.add_argument("--since", help="Start date YYYY-MM-DD for --gaps and demo-pack refresh")
    p_de2e.add_argument("--runtime", default="agy", choices=E2E_RUNTIME_CHOICES)
    p_de2e.add_argument("--model", help="Override model for QA agent")
    p_de2e.add_argument("--effort", choices=EFFORT_CHOICES)
    p_de2e.add_argument("--device", default=DEFAULT_SIMULATOR, help=f"iOS Simulator name (default: {DEFAULT_SIMULATOR})")
    p_de2e.add_argument("--host", help="Override Mac host/IP")
    p_de2e.add_argument("--skip-build", action="store_true", help="Skip Simulator sync/build on dev")
    p_de2e.add_argument("--open", action="store_true", help="Open refreshed demo-pack HTML after run")
    p_de2e.add_argument("--dry-run", action="store_true")

    return parser
