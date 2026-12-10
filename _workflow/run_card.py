#!/usr/bin/env python3
"""Thin CLI entrypoint and public compatibility facade for the `runcard` package."""
from __future__ import annotations

from runcard.adapters.git_gate import check_worktree_gate, find_red_commit, write_report
from runcard.adapters.mac_ssh import simulator_lock
from runcard.adapters.notify import load_discord_bot_config, resolve_notify_url, send_notification
from runcard.adapters.odoo_engram import ship_update_odoo
from runcard.adapters.runtime import build_fix_command, build_runtime_command
from runcard.adapters.worktree import ensure_worktree, hydrate_worktree
from runcard.cli import build_parser, main
from runcard.commands.build import cmd_build
from runcard.commands.check_pr import cmd_check, cmd_pr
from runcard.commands.clean import cmd_clean
from runcard.commands.dev import build_dev_launch_plan, cmd_dev
from runcard.commands.e2e import cmd_e2e_once as _cmd_e2e_once
from runcard.commands.e2e_heal import cmd_e2e
from runcard.commands.fix import cmd_fix
from runcard.commands.go import cmd_go
from runcard.commands.ios import cmd_ios
from runcard.commands.plan import cmd_plan
from runcard.commands.ship import cmd_ship
from runcard.commands.status import cmd_status, collect_worktree_status
from runcard.constants import (
    BASE_LINE_RE,
    BRANCH_LINE_RE,
    CardError,
    DEFAULT_CONFIG,
    DEV_SERVICES,
    FAILED_STEP_RE,
    PROJECT_PREFIXES,
    VERDICT_RE,
)
from runcard.core.config import infer_project, load_config, worktree_path
from runcard.core.dev_plan import build_wt_args, resolve_dev_services
from runcard.core.documents import (
    extract_e2e_scenario,
    extract_ship_note,
    format_odoo_note_html,
    parse_decision_file,
)
from runcard.core.mobile import (
    classify_ios_changes,
    resolve_e2e_repo_dirs as _resolve_e2e_repo_dirs,
    resolve_ios_repos,
)
from runcard.core.prompts import build_e2e_prompt
from runcard.core.quality_gate import RepoGateResult
from runcard.core.resolver import (
    derive_branch,
    derive_slug_from_prompt,
    find_branch_for_card as _find_branch_for_card,
    find_card_prompt,
    resolve_card_branch_and_repos,
    resolve_target_repos,
)
from runcard.core.verdict import classify_pr_checks, decide_heal_action, parse_e2e_verdict

__all__ = [
    "BASE_LINE_RE", "BRANCH_LINE_RE", "CardError", "DEFAULT_CONFIG", "DEV_SERVICES",
    "FAILED_STEP_RE", "PROJECT_PREFIXES", "RepoGateResult", "VERDICT_RE",
    "_cmd_e2e_once", "_find_branch_for_card", "_resolve_e2e_repo_dirs",
    "build_dev_launch_plan", "build_e2e_prompt", "build_fix_command", "build_parser",
    "build_runtime_command", "build_wt_args", "check_worktree_gate", "classify_ios_changes",
    "classify_pr_checks", "cmd_build", "cmd_check", "cmd_clean", "cmd_dev", "cmd_e2e",
    "cmd_fix", "cmd_go", "cmd_ios", "cmd_plan", "cmd_pr", "cmd_ship", "cmd_status",
    "collect_worktree_status", "decide_heal_action", "derive_branch", "derive_slug_from_prompt",
    "ensure_worktree", "extract_e2e_scenario", "extract_ship_note", "find_card_prompt",
    "find_red_commit", "format_odoo_note_html", "hydrate_worktree", "infer_project",
    "load_config", "load_discord_bot_config", "main", "parse_decision_file", "parse_e2e_verdict",
    "resolve_card_branch_and_repos", "resolve_dev_services", "resolve_ios_repos",
    "resolve_notify_url", "resolve_target_repos", "send_notification", "ship_update_odoo",
    "simulator_lock", "worktree_path", "write_report",
]

if __name__ == "__main__":
    raise SystemExit(main())
