"""Pure parsers and formatters for decision records, reports, and Odoo notes."""
from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any

from runcard.constants import BASE_LINE_RE, BRANCH_LINE_RE, E2E_SCENARIO_RE, ODOO_NOTE_RE


def parse_decision_file(path: Path, known_repos: list[str] | None = None) -> dict[str, Any]:
    """Parse Branch and referenced repos from decisions/<id>.md."""
    text = path.read_text(encoding="utf-8")
    result: dict[str, Any] = {"branch": None, "repos": []}

    branch_match = BRANCH_LINE_RE.search(text)
    branch_tail = ""
    if branch_match:
        result["branch"] = branch_match.group(1).strip()
        branch_tail = branch_match.group(2)

    base_match = BASE_LINE_RE.search(text)
    base_tail = base_match.group(1) if base_match else ""

    if known_repos:
        # Strip negated clauses like "; no reckn-host-app branch" before matching repo names.
        positive_branch = re.split(r"(?i)(?:;|,\s*)\s*no\b", branch_tail, maxsplit=1)[0]
        header_text = f"{positive_branch}\n{base_tail}"
        found: list[str] = []
        for repo in known_repos:
            if re.search(rf"(?<![A-Za-z0-9_-]){re.escape(repo)}(?![A-Za-z0-9_-])", header_text):
                found.append(repo)
        result["repos"] = found

    return result


def extract_e2e_scenario(decision_path: Path) -> str | None:
    """Extract the `## E2E scenario` section body from decisions/<id>.md, if present."""
    if not decision_path.exists():
        return None
    text = decision_path.read_text(encoding="utf-8", errors="replace")
    m = E2E_SCENARIO_RE.search(text)
    if not m:
        return None
    body = m.group(1).strip()
    return body or None


def extract_ship_note(
    card_id: str,
    branch: str,
    pr_urls: list[str],
    batch_dir: Path | None = None,
    explicit_note: str | None = None,
) -> str:
    """Resolve plain-text English chatter note: --note > reports/<id>.md Odoo section > auto summary."""
    if explicit_note and explicit_note.strip():
        return explicit_note.strip()

    if batch_dir:
        report_path = batch_dir / "reports" / f"{card_id}.md"
        if report_path.exists():
            text = report_path.read_text(encoding="utf-8", errors="replace")
            m = ODOO_NOTE_RE.search(text)
            if m and m.group(1).strip():
                return m.group(1).strip()

    links = ", ".join(pr_urls) if pr_urls else "(no PRs)"
    return f"Shipped {branch} to integration branch. PR(s): {links}"


def format_odoo_note_html(plain_note: str) -> str:
    """Wrap plain text lines as safe HTML paragraphs for Odoo mt_note chatter."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", plain_note.strip()) if p.strip()]
    if not paragraphs:
        return "<p>Shipped.</p>"
    return "".join(f"<p>{html.escape(p).replace(chr(10), '<br/>')}</p>" for p in paragraphs)
