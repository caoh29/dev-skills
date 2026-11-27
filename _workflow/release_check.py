#!/usr/bin/env python3
"""Deterministic read-only release preflight for Reck'N (Gate 1 of deploy-reckn).

Inspects origin branches across reckn-backend, dashboard, customer-expo, and reckn-host-app:
  - commits ahead & RECKN-<id> cards
  - new Django migrations (reckn-backend)
  - new env var NAMES added in the diff (never reads or prints secret values)
  - mobile native/config changes (app.config.*, eas.json, plugins/, deps) + EAS command hints
  - open PRs still targeting dev

Usage:
    python _workflow/release_check.py [--target staging|prod] [--no-fetch]
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = HERE / "projects.yaml"

CARD_RE = re.compile(r"\bRECKN-(\d+)\b", re.IGNORECASE)
MIGRATION_RE = re.compile(r"^apps/[^/]+/migrations/(?!__init__\.py$)[^/]+\.py$")
ENV_PATTERNS = [
    re.compile(r"""os\.environ(?:\.get)?\(\s*['"]([A-Z][A-Z0-9_]{2,})['"]"""),
    re.compile(r"""os\.environ\[\s*['"]([A-Z][A-Z0-9_]{2,})['"]\s*\]"""),
    re.compile(r"""os\.getenv\(\s*['"]([A-Z][A-Z0-9_]{2,})['"]"""),
    re.compile(r"""\bconfig\(\s*['"]([A-Z][A-Z0-9_]{2,})['"]"""),
    re.compile(r"""process\.env\.((?:EXPO_PUBLIC|REACT_APP|VITE)_[A-Z0-9_]+)"""),
]

# Branch comparison topology per target environment.
RECKN_TOPOLOGY: dict[str, dict[str, tuple[str, str]]] = {
    "staging": {
        "reckn-backend": ("origin/staging", "origin/dev"),
        "dashboard": ("origin/staging", "origin/dev"),
        "customer-expo": ("origin/main", "origin/dev"),
        "reckn-host-app": ("origin/main", "origin/dev"),
    },
    "prod": {
        "reckn-backend": ("origin/main", "origin/staging"),
        "dashboard": ("origin/main", "origin/staging"),
        "customer-expo": ("origin/main", "origin/dev"),
        "reckn-host-app": ("origin/main", "origin/dev"),
    },
}


def extract_cards(commit_subjects: list[str]) -> list[str]:
    found = {f"RECKN-{m.group(1)}" for line in commit_subjects for m in CARD_RE.finditer(line)}
    return sorted(found, key=lambda c: int(c.split("-")[1]))


def extract_migrations(added_files: list[str]) -> list[str]:
    return sorted(f for f in added_files if MIGRATION_RE.match(f.replace("\\", "/")))


def extract_added_env_vars(diff_text: str) -> list[str]:
    """Extract env var NAMES from added diff lines only (never values)."""
    names: set[str] = set()
    for line in diff_text.splitlines():
        if not line.startswith("+") or line.startswith("+++"):
            continue
        for pat in ENV_PATTERNS:
            for m in pat.finditer(line):
                names.add(m.group(1))
    return sorted(names)


def classify_mobile_impact(changed_files: list[str]) -> tuple[str, list[str]]:
    """Classify mobile release impact from changed file paths."""
    triggers: list[str] = []
    for raw in changed_files:
        f = raw.replace("\\", "/").lstrip("./")
        if (
            f == "app.json"
            or f.startswith("app.config.")
            or f == "eas.json"
            or f.startswith("ios/")
            or f.startswith("android/")
            or f.startswith("plugins/")
            or f in ("package.json", "pnpm-lock.yaml")
        ):
            triggers.append(f)
    if triggers:
        return "NATIVE_OR_DEPS", sorted(set(triggers))
    if changed_files:
        return "JS_ONLY", []
    return "NONE", []


def _git(repo_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_path), *args],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def _open_prs_to_dev(repo_path: Path) -> list[dict[str, Any]]:
    if shutil.which("gh") is None:
        return []
    proc = subprocess.run(
        ["gh", "pr", "list", "--base", "dev", "--state", "open", "--json", "number,title,isDraft"],
        cwd=str(repo_path),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return []


def inspect_repo(repo_name: str, repo_path: Path, base_ref: str, head_ref: str, fetch: bool = True) -> dict[str, Any]:
    if fetch:
        _git(repo_path, "fetch", "--quiet", "origin")

    rev_range = f"{base_ref}..{head_ref}"
    log_proc = _git(repo_path, "log", "--oneline", "--no-merges", rev_range)
    if log_proc.returncode != 0:
        return {"repo": repo_name, "range": rev_range, "error": log_proc.stderr.strip() or "git log failed"}

    commits = [line for line in log_proc.stdout.splitlines() if line.strip()]
    cards = extract_cards(commits)

    added_proc = _git(repo_path, "diff", "--name-only", "--diff-filter=A", rev_range)
    added_files = [f.strip() for f in added_proc.stdout.splitlines() if f.strip()]
    migrations = extract_migrations(added_files) if repo_name == "reckn-backend" else []

    changed_proc = _git(repo_path, "diff", "--name-only", rev_range)
    changed_files = [f.strip() for f in changed_proc.stdout.splitlines() if f.strip()]

    diff_proc = _git(repo_path, "diff", "-U0", rev_range)
    env_vars = extract_added_env_vars(diff_proc.stdout)

    mobile_impact, mobile_triggers = (
        classify_mobile_impact(changed_files) if repo_name in ("customer-expo", "reckn-host-app") else ("", [])
    )

    open_prs = _open_prs_to_dev(repo_path)

    return {
        "repo": repo_name,
        "range": rev_range,
        "commits": len(commits),
        "cards": cards,
        "migrations": migrations,
        "env_vars": env_vars,
        "mobile_impact": mobile_impact,
        "mobile_triggers": mobile_triggers,
        "open_prs_dev": open_prs,
    }


def render_report(target: str, rows: list[dict[str, Any]]) -> str:
    lines = [
        f"# Reck'N Release Preflight ({target.upper()})",
        "",
        "| Repo | Range | Commits | Cards | Migrations | New Env Vars | Mobile Impact | Open PRs -> dev |",
        "|---|---|---:|---|---:|---|---|---:|",
    ]
    for r in rows:
        if "error" in r:
            lines.append(f"| `{r['repo']}` | `{r['range']}` | ERR | {r['error']} | - | - | - | - |")
            continue
        cards_str = ", ".join(r["cards"]) if r["cards"] else "-"
        env_str = ", ".join(r["env_vars"]) if r["env_vars"] else "-"
        mob_str = r["mobile_impact"] or "-"
        lines.append(
            f"| `{r['repo']}` | `{r['range']}` | {r['commits']} | {cards_str} | {len(r['migrations'])} | {env_str} | {mob_str} | {len(r['open_prs_dev'])} |"
        )

    lines.append("")
    for r in rows:
        if "error" in r:
            continue
        if r["migrations"]:
            lines.append(f"## Pending Django Migrations (`{r['repo']}`)")
            for m in r["migrations"]:
                lines.append(f"- `{m}`")
            lines.append("")
        if r["mobile_triggers"]:
            lines.append(f"## Mobile Native/Config Triggers (`{r['repo']}`)")
            for t in r["mobile_triggers"]:
                lines.append(f"- `{t}`")
            profile = "staging" if target == "staging" else "production"
            if r["repo"] == "reckn-host-app":
                lines.append(f"- Reminder: `EXPO_NO_CAPABILITIES_SYNC=1 eas build --platform all --profile {profile}` -> `eas submit --platform all`")
            else:
                lines.append(f"- Reminder: check `app.config.*` & `eas.json` -> `pnpm prebuild` -> `eas build --platform all --profile {profile}` -> `eas submit --platform all`")
            lines.append("")
        if r["open_prs_dev"]:
            lines.append(f"## Open PRs Targeting `dev` (`{r['repo']}`)")
            for pr in r["open_prs_dev"]:
                draft = " [DRAFT]" if pr.get("isDraft") else ""
                lines.append(f"- #{pr['number']}{draft}: {pr['title']}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Read-only Reck'N release preflight (Gate 1).")
    p.add_argument("--target", default="staging", choices=["staging", "prod"], help="Release target (default: staging)")
    p.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="Path to projects.yaml")
    p.add_argument("--no-fetch", action="store_true", help="Skip git fetch origin (use local remote-tracking refs)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    with open(args.config, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    repos_by_name = {r["name"]: Path(r["path"]) for r in cfg["projects"]["reckn"]["repos"]}
    topology = RECKN_TOPOLOGY[args.target]
    rows = [
        inspect_repo(name, repos_by_name[name], base_ref, head_ref, fetch=not args.no_fetch)
        for name, (base_ref, head_ref) in topology.items()
        if name in repos_by_name
    ]
    print(render_report(args.target, rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
