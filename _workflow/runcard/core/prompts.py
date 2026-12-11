"""Pure prompt builders for builder, fix, E2E QA, self-heal, and task-prompt."""
from __future__ import annotations

from pathlib import Path

from runcard.constants import MAC_ENV_PREFIX


def build_resume_note() -> str:
    return (
        "Resume note: this worktree already has commits after the RED commit or uncommitted changes. "
        "Inspect `git log` and `git status` first, and continue from where the previous runtime stopped."
    )


def build_task_prompt_instruction(card_id: str) -> str:
    return (
        f"Run the task-prompt skill for Odoo card {card_id}. "
        f"Download any Odoo attachments with _workflow/fetch_attachments.py into assets/."
    )


def build_fix_prompt(
    branch: str,
    decision_path: Path,
    feedback: str | None,
    notes_path: Path | None = None,
) -> str:
    dec_ref = f"Context: {decision_path}. " if decision_path.exists() else ""
    notes_ref = (
        f"Handoff notes: read `{notes_path}` first if it exists (contains prior E2E findings, bugs, and confirmations); "
        f"before finishing, append a concise 3-6 bullet `## Fix (<timestamp>)` summary (what changed + commit SHA) to `{notes_path}` so the next E2E session has full context without bloat. "
        if notes_path
        else ""
    )
    if feedback:
        return (
            f"QA iteration on branch {branch}. {dec_ref}{notes_ref}"
            f"Apply this feedback, add/update tests as needed, run repo checks, and commit cleanly: {feedback}"
        )
    return (
        f"QA iteration on branch {branch}. {dec_ref}{notes_ref}"
        f"Inspect git log, git status, and the handoff notes, then address the open bugs or wait for Camilo's QA feedback."
    )


def build_heal_feedback(attempt: int, max_heal: int, failed_step: str, notes_path: Path) -> str:
    return (
        f"Self-heal round {attempt + 1}/{max_heal} after E2E FAIL_PRODUCT "
        f"(failed step: {failed_step or 'see notes'}). "
        f"Read {notes_path} for the exact E2E failure, fix the root cause without modifying RED test files, "
        f"run repo checks, and commit cleanly."
    )


def build_e2e_prompt(
    card_id: str,
    branch: str,
    repo_name: str,
    ssh_target: str,
    simulator: str,
    scenario: str,
    evidence_dir: Path,
    qa_accounts_path: Path | None = None,
    notes_path: Path | None = None,
    repo_dirs: list[tuple[str, Path]] | None = None,
    metro_port: int | None = None,
) -> str:
    remote_tmp = f"/tmp/e2e-{card_id}"
    repos_block = ""
    if repo_dirs:
        repo_lines = "\n".join(f"- `{name}`: `{path}`" for name, path in repo_dirs)
        repos_block = (
            f"## Local Card Repos (already added via --add-dir)\n"
            f"{repo_lines}\n"
            f"Use these repos to inspect backend/mobile routes and models directly, answer implementation questions from code, "
            f"or run local backend management commands (e.g. settlement/fixtures) when a step requires it.\n\n"
        )
    qa_line = (
        f"0. Staging QA test accounts & reusable QA entity mappings live locally at `{qa_accounts_path}` — read it first. "
        f"If Camilo confirms any reusable QA fact during this session (venue login, Colombian venue, display-name <-> email mapping, safe QA venue), "
        f"update `{qa_accounts_path}` immediately so future runs never re-ask. "
        f"NEVER print passwords, auth headers, or session tokens from Metro/API logs in reports, notes, or screenshots.\n"
        if qa_accounts_path and qa_accounts_path.exists()
        else ""
    )
    notes_line = (
        f"0b. Card handoff notes live at `{notes_path}` — read it first if it exists (contains prior E2E runs, bugs found, fixes landed, and Camilo's confirmations for this card; do not re-ask already-confirmed facts). "
        f"Before ending this session, append a concise 5-10 bullet `## E2E ({repo_name})` summary to `{notes_path}` "
        f"(steps passed, exact bugs/blockers left, confirmed test env facts, and the exact `E2E VERDICT:` + `FAILED STEP:` lines — keep it short, no raw logs).\n"
        if notes_path
        else ""
    )
    fixture_line = (
        f"0c. Solve missing QA setup before giving up: reuse existing QA accounts first; if a step requires a state none of them have "
        f"(e.g. draft profile, hidden organizer, past/finished event), create disposable dev/staging QA fixtures prefixed "
        f"`qa-e2e-{card_id}-*@yopmail.com` (accounts) or `QA E2E {card_id}` (events/records), or run backend management commands from the local backend repo above. "
        f"Never touch real users or non-QA venues. Clean up disposable fixtures before closing (or list any leftovers in `{notes_path or 'your report'}`). "
        f"Reserve `BLOCKED` strictly for unresolved business-rule ambiguities or missing external credentials/secrets.\n"
    )
    metro_note = f", Metro port {metro_port}" if metro_port is not None else ""
    return (
        f"You are running automated mobile E2E QA for card {card_id} ({branch}, repo {repo_name}) "
        f"on the Mac iOS Simulator '{simulator}' over SSH ({ssh_target}{metro_note}).\n\n"
        f"{repos_block}"
        f"## E2E Scenario (from decisions/{card_id}.md)\n{scenario}\n\n"
        f"## Instructions\n"
        f"{qa_line}"
        f"{notes_line}"
        f"{fixture_line}"
        f"1. Run all agent-device commands on the Mac via:\n"
        f"   ssh -o BatchMode=yes {ssh_target} '{MAC_ENV_PREFIX}; agent-device ...'\n"
        f"2. Discover the installed app id if needed (`agent-device apps`), then `agent-device open <app> --foreground`.\n"
        f"3. Execute every step in the E2E scenario using `press`/`fill`/`scroll` with `--settle`, verifying named expectations with `wait text`, `is`, `get`, or `find text ... exists`.\n"
        f"4. MANDATORY screenshots for every executed step:\n"
        f"   - Capture at least one screenshot per scenario step (key state before/after actions, and every failure or blocker) via "
        f"`agent-device screenshot {remote_tmp}/<NN>-<step-slug>.png` (zero-padded `01-...`, `02-...`).\n"
        f"   - Copy ALL captured screenshots from the Mac to `{evidence_dir}` via `scp {ssh_target}:{remote_tmp}/*.png \"{evidence_dir}/\"`.\n"
        f"   - Reference each screenshot filename next to its step in `{notes_path or 'your report'}`. Do NOT emit `E2E VERDICT: PASS` with 0 screenshots saved in `{evidence_dir}`.\n"
        f"5. Always finish with `agent-device close`.\n"
        f"6. End your response (and your `{notes_path}` entry) with these exact four lines (never emit bare `FAIL`):\n"
        f"   E2E VERDICT: PASS | FAIL_PRODUCT | FAIL_ENV | BLOCKED\n"
        f"   FAILED STEP: <step number/name, or none>\n"
        f"   FOLLOW-UPS: <semicolon-separated out-of-scope bugs/polish to propose as new cards, or none>\n"
        f"   LEFTOVERS: <remaining staging QA data/env debt to clean up, or none>\n"
        f"   (Use FAIL_PRODUCT for confirmed code/UI bugs, FAIL_ENV for Metro/Redis/Simulator crashes, BLOCKED for unresolved business-rule ambiguities or missing external credentials/secrets. Never auto-create Odoo cards or email clients for follow-ups.)\n"
    )
