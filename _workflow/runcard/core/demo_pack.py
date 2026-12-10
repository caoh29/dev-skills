"""Pure demo-pack card parsing, role grouping, bullet extraction, and screenshot sampling."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from runcard.constants import DEMO_ROLE_ORDER

CARD_ID_RE = re.compile(r"(?:RECKN-|#|/|\b)(\d{4})\b", re.IGNORECASE)
PR_NUM_RE = re.compile(r"Merge pull request #(\d+)\s+from\s+\S+/(\S+)", re.IGNORECASE)
NUMBERED_STEP_RE = re.compile(r"^\s*(?:\d+[.)]\s+|-\s+\*\*(?:Step|Pass)\b)(.+)$", re.IGNORECASE)
CAVEAT_RE = re.compile(
    r"(?i)(?:not covered|not run|not verified|leftover|caveat|open bug|bug|pending|still fails|blocked|warning)"
)
HEADING_TITLE_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)


@dataclass
class DemoCard:
    card_id: str
    title: str
    repos: list[str] = field(default_factory=list)
    prs: list[str] = field(default_factory=list)
    last_merged_date: str = ""
    role: str = "Customer / General"
    demo_steps: list[str] = field(default_factory=list)
    caveats: list[str] = field(default_factory=list)
    screenshots: list[Path] = field(default_factory=list)
    total_screenshots: int = 0
    decision_path: Path | None = None
    notes_path: Path | None = None


def parse_merge_line(line: str) -> tuple[str | None, str | None, str, str, str]:
    """Parse `sha|YYYY-MM-DD|email|subject` from git log into (card_id, pr_label, date, email, subject)."""
    parts = line.strip().split("|", 3)
    if len(parts) < 4:
        return None, None, "", "", ""
    _, merged_date, email, subject = parts
    pr_match = PR_NUM_RE.search(subject)
    if not pr_match:
        return None, None, merged_date.strip(), email.strip().lower(), subject.strip()
    pr_label = f"#{pr_match.group(1)}"
    branch_hint = pr_match.group(2)
    id_match = CARD_ID_RE.search(branch_hint) or CARD_ID_RE.search(subject)
    card_id = id_match.group(1) if id_match else None
    return card_id, pr_label, merged_date.strip(), email.strip().lower(), subject.strip()


def classify_demo_role(title: str, repos: list[str], text_hint: str = "") -> str:
    """Group a card by primary demo persona to minimize account switches during live demos."""
    blob = f"{title} {text_hint}".lower()
    repo_set = set(repos)
    if repo_set == {"dashboard"} or (
        "dashboard" in repo_set and not (repo_set & {"customer-expo", "reckn-host-app"})
    ):
        return "Dashboard / Payouts"
    if "reckn-host-app" in repo_set and "customer-expo" not in repo_set:
        return "Host / Venue"
    if any(k in blob for k in ("entertainer", "gig", "package", "link in bio", "standing ovation", "ovation")):
        return "Entertainer"
    if any(k in blob for k in ("organizer", "co-host", "invite status", "pitch")):
        return "Organizer"
    if any(k in blob for k in ("host", "venue", "restaurant", "payout", "settlement", "stripe", "wompi")):
        return "Host / Venue" if "reckn-host-app" in repo_set else "Dashboard / Payouts"
    return "Customer / General"


def extract_title(card_id: str, decision_text: str, subjects: list[str]) -> str:
    """Extract human-readable card title from decision heading or fallback merge subject."""
    if decision_text:
        m = HEADING_TITLE_RE.search(decision_text)
        if m:
            raw = m.group(1).strip()
            if not re.fullmatch(rf"(?:RECKN-)?{re.escape(card_id)}\s+decision", raw, flags=re.I):
                cleaned = re.sub(
                    rf"^(?:Task:\s*)?(?:RECKN-)?{re.escape(card_id)}\s*[:—-]\s*", "", raw, flags=re.I
                )
                if cleaned and cleaned.lower() != "decision":
                    return cleaned[:120]
    for subj in subjects:
        m = PR_NUM_RE.search(subj)
        if m:
            slug = re.sub(rf"^(?:RECKN-)?{re.escape(card_id)}-", "", m.group(2), flags=re.I)
            return slug.replace("-", " ").strip().capitalize()[:120]
    return f"Card {card_id}"


def extract_demo_steps_and_caveats(
    scenario_text: str | None,
    decision_text: str,
    notes_text: str,
    *,
    max_steps: int = 5,
    max_caveats: int = 4,
) -> tuple[list[str], list[str]]:
    """Extract short click-by-click demo bullets and caveats without dumping full specs."""
    steps: list[str] = []
    source = scenario_text or decision_text
    if source:
        for line in source.splitlines():
            m = NUMBERED_STEP_RE.match(line)
            if not m:
                continue
            cleaned = re.sub(r"\s+", " ", m.group(1).replace("**", "").strip())
            if len(cleaned) > 180:
                cleaned = cleaned[:177].rstrip() + "..."
            if cleaned and cleaned not in steps:
                steps.append(cleaned)
            if len(steps) >= max_steps:
                break

    caveats: list[str] = []
    for line in (notes_text or "").splitlines():
        stripped = line.strip().lstrip("-* ").replace("**", "").strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("|---"):
            continue
        if CAVEAT_RE.search(stripped):
            compact = re.sub(r"\s+", " ", stripped)
            if len(compact) > 180:
                compact = compact[:177].rstrip() + "..."
            if compact not in caveats:
                caveats.append(compact)
            if len(caveats) >= max_caveats:
                break

    return steps, caveats


def pick_key_screenshots(paths: list[Path], max_shots: int = 4) -> list[Path]:
    """Select evenly-spaced representative screenshots (first, middle, last) up to max_shots."""
    ordered = sorted(paths, key=lambda p: p.name.lower())
    if max_shots <= 0 or len(ordered) <= max_shots:
        return ordered[: max(0, max_shots)]
    if max_shots == 1:
        return [ordered[0]]
    idxs = sorted({round(i * (len(ordered) - 1) / (max_shots - 1)) for i in range(max_shots)})
    return [ordered[i] for i in idxs]


def group_cards_by_role(cards: list[DemoCard]) -> list[tuple[str, list[DemoCard]]]:
    """Group DemoCards in deterministic persona order, omitting empty buckets."""
    buckets: dict[str, list[DemoCard]] = {role: [] for role in DEMO_ROLE_ORDER}
    for card in cards:
        buckets.setdefault(card.role, []).append(card)
    ordered: list[tuple[str, list[DemoCard]]] = []
    for role in DEMO_ROLE_ORDER:
        items = sorted(buckets.get(role, []), key=lambda c: c.card_id)
        if items:
            ordered.append((role, items))
    return ordered
