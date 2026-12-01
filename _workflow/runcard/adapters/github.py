"""GitHub CLI (`gh`) adapter for PR inspection, creation, ready, and merge operations."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from runcard.adapters.shell import run


def find_pr_url_by_head(cwd: Path, branch: str) -> str | None:
    proc = run(
        ["gh", "pr", "list", "--head", branch, "--json", "url", "--jq", ".[0].url"],
        cwd=cwd,
        check=False,
    )
    if proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout.strip()
    return None


def view_pr_raw(cwd: Path, branch: str, fields: str) -> subprocess.CompletedProcess[str]:
    return run(["gh", "pr", "view", branch, "--json", fields], cwd=cwd, check=False)


def view_pr(cwd: Path, branch: str, fields: str) -> dict[str, Any] | None:
    proc = view_pr_raw(cwd, branch, fields)
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    return json.loads(proc.stdout)


def create_pr(
    cwd: Path,
    *,
    base: str,
    head: str,
    title: str,
    body: str,
    draft: bool = True,
) -> subprocess.CompletedProcess[str]:
    argv = [
        "gh", "pr", "create",
        "--base", base,
        "--head", head,
        "--title", title,
        "--body", body,
    ]
    if draft:
        argv.insert(3, "--draft")
    return run(argv, cwd=cwd, check=False)


def mark_pr_ready(cwd: Path, number: int | str) -> subprocess.CompletedProcess[str]:
    return run(["gh", "pr", "ready", str(number)], cwd=cwd, check=False)


def merge_pr(cwd: Path, number: int | str) -> subprocess.CompletedProcess[str]:
    return run(["gh", "pr", "merge", str(number), "--merge"], cwd=cwd, check=False)
