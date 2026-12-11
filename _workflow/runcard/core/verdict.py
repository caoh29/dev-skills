"""Pure E2E verdict parsing, self-heal convergence rules, and PR check classification."""
from __future__ import annotations

from typing import Any

from runcard.constants import (
    FAILING_CHECK_CONCLUSIONS,
    FAILED_STEP_RE,
    FOLLOW_UPS_RE,
    LEFTOVERS_RE,
    PENDING_CHECK_CONCLUSIONS,
    PENDING_CHECK_STATUSES,
    VERDICT_RE,
)


def parse_e2e_verdict(text: str) -> tuple[str, str]:
    """Parse the last (verdict, failed_step) from E2E output or notes.

    Returns verdict in {'PASS', 'FAIL_PRODUCT', 'FAIL_ENV', 'BLOCKED', 'UNKNOWN'} and failed_step ('' if none).
    """
    verdict = "UNKNOWN"
    for m in VERDICT_RE.finditer(text or ""):
        raw = m.group(1).upper()
        tail = (m.group(2) or "").lower()
        if raw == "PASS":
            verdict = "PASS"
        elif raw in ("FAIL_PRODUCT", "FAIL_ENV", "BLOCKED"):
            verdict = raw
        elif raw == "FAIL":
            verdict = "BLOCKED" if "blocked" in tail else "FAIL_PRODUCT"

    failed_step = ""
    for m in FAILED_STEP_RE.finditer(text or ""):
        val = m.group(1).strip()
        failed_step = "" if val.lower() in ("none", "n/a", "-") else val

    return verdict, failed_step


def _split_review_items(raw: str) -> list[str]:
    val = raw.strip()
    if not val or val.lower() in ("none", "n/a", "-"):
        return []
    return [part.strip(" -*") for part in val.split(";") if part.strip(" -*")]


def parse_e2e_review(text: str) -> dict[str, list[str]]:
    """Extract the last FOLLOW-UPS and LEFTOVERS lists from E2E output or notes."""
    follow_ups: list[str] = []
    leftovers: list[str] = []
    for m in FOLLOW_UPS_RE.finditer(text or ""):
        follow_ups = _split_review_items(m.group(1))
    for m in LEFTOVERS_RE.finditer(text or ""):
        leftovers = _split_review_items(m.group(1))
    return {"follow_ups": follow_ups, "leftovers": leftovers}


def decide_heal_action(
    verdict: str,
    failed_step: str,
    prev_failed_step: str | None,
    attempt: int,
    max_heal: int,
) -> tuple[str, str]:
    """Pure convergence decision: returns (action, reason).

    Actions: 'done' | 'heal_product' | 'heal_env' | 'stop'
    """
    if verdict == "PASS":
        return "done", "E2E passed"
    if verdict == "BLOCKED":
        return "stop", "blocked on business rule, credentials, or staging prerequisite (escalating to human)"
    if verdict == "UNKNOWN":
        return "stop", "no structured E2E VERDICT found (escalating to human)"
    if attempt >= max_heal:
        return "stop", f"max-heal budget ({max_heal}) exhausted"
    if verdict == "FAIL_ENV":
        return "heal_env", "environment/Metro/Simulator failure; restarting remote Metro and retrying E2E"
    if verdict == "FAIL_PRODUCT":
        if failed_step and prev_failed_step and failed_step.lower() == prev_failed_step.lower():
            return "stop", f"stagnation detected: step '{failed_step}' failed twice in a row"
        return "heal_product", f"product failure ({failed_step or 'unspecified step'}); launching fix then retrying E2E"
    return "stop", f"unhandled verdict '{verdict}'"


def classify_pr_checks(rollup: list[dict[str, Any]] | None) -> tuple[str, list[str]]:
    """Classify GitHub statusCheckRollup into ('PASS'|'PENDING'|'FAIL', details)."""
    if not rollup:
        return "PASS", ["no CI checks configured"]

    failing: list[str] = []
    pending: list[str] = []
    for item in rollup:
        name = item.get("name") or item.get("context") or "check"
        status = (item.get("status") or "").upper()
        conclusion = (item.get("conclusion") or item.get("state") or "").upper()

        if conclusion in FAILING_CHECK_CONCLUSIONS:
            failing.append(f"{name}={conclusion}")
        elif status in PENDING_CHECK_STATUSES or conclusion in PENDING_CHECK_CONCLUSIONS:
            pending.append(f"{name}={status or conclusion or 'PENDING'}")

    if failing:
        return "FAIL", failing
    if pending:
        return "PENDING", pending
    return "PASS", [f"{len(rollup)} check(s) green"]
