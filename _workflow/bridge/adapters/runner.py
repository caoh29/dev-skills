"""Subprocess execution adapter for `run-card` and CLI commands."""
from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

from bridge.constants import REPO_ROOT


def run_argv_sync(argv: list[str], cwd: Path = REPO_ROOT) -> tuple[int, str]:
    """Execute a subprocess synchronously and return `(returncode, combined_output)`."""
    proc = subprocess.run(
        argv,
        cwd=str(cwd),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    out = "\n".join(part for part in (proc.stdout.strip(), proc.stderr.strip()) if part)
    return proc.returncode, out


async def run_argv(argv: list[str], cwd: Path = REPO_ROOT) -> tuple[int, str]:
    """Run a subprocess off the Discord event loop thread."""
    return await asyncio.to_thread(run_argv_sync, argv, cwd)
