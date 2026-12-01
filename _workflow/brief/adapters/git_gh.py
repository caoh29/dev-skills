"""Read-only Git and GitHub CLI adapters for brief collection."""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from brief.adapters.shell import run_command
from brief.constants import GH_PR_LIMIT, GH_TIMEOUT_SEC, SourceUnavailable


class GitCLI:
    """Read-only git: log, rev-parse, rev-list. Never fetches, checks out, or writes."""

    def _check(self, path: str) -> None:
        if not Path(path).is_dir():
            raise SourceUnavailable(f"path not found: {path}")

    def current_branch(self, path: str) -> str:
        self._check(path)
        return run_command(["git", "-C", path, "branch", "--show-current"]).strip() or "(detached)"

    def ahead_behind(self, path: str, ref: str) -> tuple[int, int]:
        self._check(path)
        out = run_command(["git", "-C", path, "rev-list", "--left-right", "--count", f"HEAD...{ref}"]).split()
        return int(out[0]), int(out[1])

    def commits(self, path: str, since: datetime, emails: list[str]) -> list[dict[str, Any]]:
        self._check(path)
        cmd = [
            "git",
            "-C",
            path,
            "log",
            "--all",
            "--no-merges",
            "--date-order",
            f"--since={since.isoformat()}",
            "--format=%h%x1f%cI%x1f%s",
        ]
        cmd += [f"--author={email}" for email in emails]
        rows: list[dict[str, Any]] = []
        for line in run_command(cmd).splitlines():
            parts = line.split("\x1f")
            if len(parts) == 3:
                rows.append({"sha": parts[0], "date": parts[1], "subject": parts[2]})
        return rows


class GhCLI:
    """Read-only GitHub CLI adapter for listing open PRs authored by @me."""

    def open_prs(self, path: str) -> list[dict[str, Any]]:
        if not shutil.which("gh"):
            raise SourceUnavailable("gh not installed")
        if not Path(path).is_dir():
            raise SourceUnavailable(f"path not found: {path}")
        raw = run_command(
            [
                "gh",
                "pr",
                "list",
                "--author",
                "@me",
                "--state",
                "open",
                "--limit",
                str(GH_PR_LIMIT),
                "--json",
                "number,title,headRefName,baseRefName,url,isDraft",
            ],
            cwd=path,
            timeout=GH_TIMEOUT_SEC,
        )
        return [
            {
                "number": pr["number"],
                "title": pr["title"],
                "head": pr["headRefName"],
                "base": pr["baseRefName"],
                "url": pr["url"],
                "draft": pr.get("isDraft", False),
            }
            for pr in json.loads(raw or "[]")
        ]
