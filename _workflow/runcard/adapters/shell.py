"""Subprocess, git, live streaming, and Windows Terminal launcher helpers."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from runcard.constants import CardError
from runcard.core.dev_plan import build_wt_args, encode_ps_command


def run(
    cmd: list[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    check: bool = True,
    capture: bool = True,
) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=merged_env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=capture,
        check=check,
    )


def git(repo_path: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return run(["git", "-C", str(repo_path), *args], check=check)


def stream(
    cmd: list[str],
    cwd: Path,
    env: dict[str, str] | None = None,
) -> tuple[int, str]:
    """Run a command streaming merged stdout/stderr live while capturing full output."""
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    chunks: list[str] = []
    with subprocess.Popen(
        cmd,
        cwd=str(cwd),
        env=merged_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    ) as child:
        assert child.stdout is not None
        for line in child.stdout:
            print(line, end="", flush=True)
            chunks.append(line)
        rc_code = child.wait()
    return rc_code, "".join(chunks)


def launch_wt(tabs: list[tuple[str, Path, str]], inline_hint: str = "") -> None:
    """Spawn Windows Terminal tabs for the given (title, cwd, ps_cmd) list."""
    if shutil.which("wt") is None:
        suffix = f" ({inline_hint})" if inline_hint else ""
        raise CardError(f"Windows Terminal ('wt') is not available in PATH{suffix}")
    subprocess.Popen(build_wt_args(tabs))


__all__ = ["build_wt_args", "encode_ps_command", "git", "launch_wt", "run", "stream"]
