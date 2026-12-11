"""Pure terminal tables, report summaries, and PR title formatting."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from runcard.core.quality_gate import RepoGateResult


def format_pr_title(branch_prefix: str, card_id: str, slug: str) -> str:
    return f"{branch_prefix}-{card_id}: {slug}" if branch_prefix else f"{card_id}: {slug}"


def format_gate_results(results: list[RepoGateResult]) -> list[str]:
    lines: list[str] = []
    for r in results:
        status = "PASS" if r.passed else "FAIL"
        lines.append(
            f"[gate] {r.repo_name}: {status} "
            f"(red={r.red_sha[:8] if r.red_sha else 'none'}, commits_after={r.commits_after_red}, "
            f"dirty={len(r.dirty_files)}, modified_red={len(r.modified_red_files)})"
        )
        for err in r.errors:
            lines.append(f"       - {err}")
    return lines


def format_status_table(rows: list[dict[str, Any]], worktrees_root: str) -> str:
    if not rows:
        return f"[status] no active worktrees under {worktrees_root}"
    lines = [
        "| Branch | Repo | Tree | Ahead | PR | Checks |",
        "|---|---|---|---:|---|---|",
    ]
    for r in rows:
        tree = "clean" if r["dirty"] == 0 else f"{r['dirty']} dirty"
        lines.append(f"| `{r['branch']}` | `{r['repo']}` | {tree} | {r['ahead']} | {r['pr']} | {r['checks']} |")
    return "\n".join(lines)


def format_e2e_report(
    card_id: str,
    repo_name: str,
    device: str,
    runtime_name: str,
    evidence_dir: Path,
    output_text: str,
    screenshots: list[str] | None = None,
    follow_ups: list[str] | None = None,
    leftovers: list[str] | None = None,
) -> str:
    shots = screenshots or []
    fups = follow_ups or []
    lefts = leftovers or []
    if shots:
        gallery = "\n".join(f"- `{name}`\n\n  ![{name}]({evidence_dir.name}/{name})" for name in shots)
    else:
        gallery = "_Warning: 0 screenshots were found in the evidence directory._"
    fup_block = "\n".join(f"- [ ] {item}" for item in fups) if fups else "_None._"
    left_block = "\n".join(f"- {item}" for item in lefts) if lefts else "_None._"
    return (
        f"# Card {card_id} E2E Report\n\n"
        f"- **Repo:** `{repo_name}`\n"
        f"- **Simulator:** `{device}`\n"
        f"- **Runtime:** `{runtime_name}`\n"
        f"- **Evidence dir:** `{evidence_dir}`\n"
        f"- **Screenshots:** {len(shots)}\n"
        f"- **Suggested follow-ups:** {len(fups)}\n\n"
        f"## Post-E2E Review\n\n"
        f"### Suggested Follow-ups (manual approval only)\n\n"
        f"{fup_block}\n\n"
        f"### Leftover QA Data / Env Debt\n\n"
        f"{left_block}\n\n"
        f"## Screenshots ({len(shots)})\n\n"
        f"{gallery}\n\n"
        f"## Output\n\n```\n"
        f"{output_text.strip()}\n```\n"
    )
