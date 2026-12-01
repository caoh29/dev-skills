"""Pure RED-test quality gate rules and build report rendering."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class RepoGateResult:
    repo_name: str
    worktree: Path
    passed: bool
    red_sha: str | None = None
    commits_after_red: int = 0
    dirty_files: list[str] = field(default_factory=list)
    modified_red_files: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    commit_log: str = ""
    diffstat: str = ""


def select_red_commit(log_output: str, card_id: str, branch_prefix: str = "") -> str | None:
    """Locate the latest planner RED test commit from `git log --format=%H\\x1f%s` output."""
    if not (log_output or "").strip():
        return None

    card_tag = f"{branch_prefix}-{card_id}" if branch_prefix else card_id
    strict_re = re.compile(
        rf"^test(?:\([^)]*\))?:.*\(\s*(?:{re.escape(card_tag)}|{re.escape(card_id)})\s*\)",
        re.IGNORECASE,
    )
    fallback_sha: str | None = None

    for line in log_output.splitlines():
        if "\x1f" not in line:
            continue
        sha, subject = line.split("\x1f", 1)
        if strict_re.search(subject):
            return sha
        if fallback_sha is None and re.match(r"^test(?:\([^)]*\))?:", subject, re.IGNORECASE):
            fallback_sha = sha

    return fallback_sha


def evaluate_worktree_gate(
    repo_name: str,
    wt_path: Path,
    *,
    exists: bool,
    dirty_files: list[str],
    red_sha: str | None,
    commits_after_red: int = 0,
    modified_red_files: list[str] | None = None,
    commit_log: str = "",
    diffstat: str = "",
) -> RepoGateResult:
    """Evaluate all 3 quality gate checks from already-collected git facts."""
    if not exists:
        return RepoGateResult(
            repo_name=repo_name,
            worktree=wt_path,
            passed=False,
            errors=[f"Worktree does not exist: {wt_path}"],
        )

    errors: list[str] = []
    if dirty_files:
        errors.append(f"Working tree is dirty ({len(dirty_files)} item(s))")

    if not red_sha:
        errors.append("No RED test commit found on branch")
        return RepoGateResult(
            repo_name=repo_name,
            worktree=wt_path,
            passed=False,
            dirty_files=dirty_files,
            errors=errors,
        )

    if commits_after_red < 1:
        errors.append(f"No new commits after RED commit {red_sha[:8]}")

    mod_files = list(modified_red_files or [])
    if mod_files:
        errors.append(f"RED test file(s) modified after RED commit: {', '.join(mod_files)}")

    return RepoGateResult(
        repo_name=repo_name,
        worktree=wt_path,
        passed=not errors,
        red_sha=red_sha,
        commits_after_red=commits_after_red,
        dirty_files=dirty_files,
        modified_red_files=mod_files,
        errors=errors,
        commit_log=commit_log,
        diffstat=diffstat,
    )


def render_build_report(
    card_id: str,
    branch: str,
    runtime: str,
    results: list[RepoGateResult],
    builder_output: str,
    generated_at: str | None = None,
) -> str:
    """Render the Markdown build report body for reports/<card_id>.md."""
    overall = "PASS" if all(r.passed for r in results) else "FAIL"
    now_iso = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [
        f"# Card {card_id} Build Report",
        "",
        f"- **Status:** {overall}",
        f"- **Branch:** `{branch}`",
        f"- **Runtime:** `{runtime}`",
        f"- **Generated:** {now_iso}",
        "",
        "## Quality Gate",
        "",
    ]

    for r in results:
        state = "PASS" if r.passed else "FAIL"
        lines.append(f"### {r.repo_name} — {state}")
        lines.append(f"- Worktree: `{r.worktree}`")
        lines.append(f"- RED commit: `{r.red_sha[:8] if r.red_sha else 'none'}`")
        lines.append(f"- Commits after RED: {r.commits_after_red}")
        lines.append(f"- Working tree clean: {'yes' if not r.dirty_files else 'no'}")
        lines.append(f"- RED files untouched: {'yes' if not r.modified_red_files else 'no'}")
        if r.errors:
            lines.append("- Errors:")
            for err in r.errors:
                lines.append(f"  - {err}")
        if r.commit_log:
            lines.extend(["", "#### Commits", "```", r.commit_log, "```"])
        if r.diffstat:
            lines.extend(["", "#### Diffstat", "```", r.diffstat, "```"])
        lines.append("")

    lines.extend([
        "## Builder Output",
        "",
        "```",
        builder_output.strip() or "(no output captured)",
        "```",
        "",
    ])
    return "\n".join(lines)
