"""Subprocess helper and once-per-run adapter memoization."""
from __future__ import annotations

import subprocess
from typing import Any, Callable

from brief.constants import CMD_TIMEOUT_SEC, SourceUnavailable


def run_command(cmd: list[str], cwd: str | None = None, timeout: int = CMD_TIMEOUT_SEC) -> str:
    """Execute a read-only CLI command and return stdout, or raise SourceUnavailable."""
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise SourceUnavailable(f"{cmd[0]} not installed") from exc
    except subprocess.TimeoutExpired as exc:
        raise SourceUnavailable(f"{cmd[0]} timed out after {timeout}s") from exc
    if proc.returncode != 0:
        first_line = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip().splitlines()[0]
        raise SourceUnavailable(first_line)
    return proc.stdout


def memoize_factory(factory: Callable[[], Any]) -> Callable[[], Any]:
    """Build an adapter once and replay the same instance or failure for every project."""
    cache: dict[str, Any] = {}

    def get() -> Any:
        if "v" not in cache and "e" not in cache:
            try:
                cache["v"] = factory()
            except Exception as exc:  # noqa: BLE001
                cache["e"] = exc
        if "e" in cache:
            raise cache["e"]
        return cache["v"]

    return get
