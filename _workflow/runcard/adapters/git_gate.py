"""Git inspection adapter for the RED-test quality gate and build report persistence."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from runcard.adapters.shell import git
from runcard.core.quality_gate import (
    RepoGateResult,
    evaluate_worktree_gate,
    render_build_report,
    select_red_commit,
)


def find_red_commit(repo_path: Path, card_id: str, branch_prefix: str = "") -> str | None:
    """Locate the latest planner RED test commit on HEAD."""
    proc = git(repo_path, "log", "--format=%H\x1f%s", "-n", "100", check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    return select_red_commit(proc.stdout, card_id=card_id, branch_prefix=branch_prefix)


def check_worktree_gate(
    repo_name: str,
    wt_path: Path,
    card_id: str,
    branch_prefix: str = "",
) -> RepoGateResult:
    """Collect git state from a worktree and run all 3 pure quality gate checks."""
    if not wt_path.exists():
        return evaluate_worktree_gate(
            repo_name, wt_path, exists=False, dirty_files=[], red_sha=None
        )

    status_proc = git(wt_path, "status", "--porcelain", check=False)
    dirty_files = [line.strip() for line in status_proc.stdout.splitlines() if line.strip()]

    red_sha = find_red_commit(wt_path, card_id=card_id, branch_prefix=branch_prefix)
    if not red_sha:
        return evaluate_worktree_gate(
            repo_name, wt_path, exists=True, dirty_files=dirty_files, red_sha=None
        )

    count_proc = git(wt_path, "rev-list", "--count", f"{red_sha}..HEAD", check=False)
    commits_after = int(count_proc.stdout.strip() or "0") if count_proc.returncode == 0 else 0

    red_files_proc = git(
        wt_path, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", red_sha, check=False
    )
    red_files = [f.strip() for f in red_files_proc.stdout.splitlines() if f.strip()]

    modified_red_files: list[str] = []
    if red_files and commits_after >= 1:
        mod_proc = git(wt_path, "diff", "--name-only", f"{red_sha}..HEAD", "--", *red_files, check=False)
        modified_red_files = [f.strip() for f in mod_proc.stdout.splitlines() if f.strip()]

    log_proc = git(wt_path, "log", "--oneline", f"{red_sha}..HEAD", check=False)
    stat_proc = git(wt_path, "diff", "--stat", f"{red_sha}..HEAD", check=False)

    return evaluate_worktree_gate(
        repo_name,
        wt_path,
        exists=True,
        dirty_files=dirty_files,
        red_sha=red_sha,
        commits_after_red=commits_after,
        modified_red_files=modified_red_files,
        commit_log=log_proc.stdout.strip(),
        diffstat=stat_proc.stdout.strip(),
    )


def has_wip_in_worktrees(
    worktrees: list[tuple[dict[str, Any], Path]],
    card_id: str,
    branch_prefix: str,
) -> bool:
    for _, wt in worktrees:
        if not wt.exists():
            continue
        if git(wt, "status", "--porcelain", check=False).stdout.strip():
            return True
        red_sha = find_red_commit(wt, card_id=card_id, branch_prefix=branch_prefix)
        if red_sha:
            cnt = git(wt, "rev-list", "--count", f"{red_sha}..HEAD", check=False).stdout.strip()
            if cnt.isdigit() and int(cnt) > 0:
                return True
    return False


def write_report(
    batch_dir: Path,
    card_id: str,
    branch: str,
    runtime: str,
    results: list[RepoGateResult],
    builder_output: str,
) -> Path:
    reports_dir = batch_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"{card_id}.md"
    content = render_build_report(card_id, branch, runtime, results, builder_output)
    report_path.write_text(content, encoding="utf-8")
    return report_path
