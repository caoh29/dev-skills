"""Local dev pre-flight checks: TCP port occupancy, PID termination, and Django venv validation."""
from __future__ import annotations

import os
import signal
from pathlib import Path

from runcard.adapters.shell import run


def parse_netstat_listening_pids(output: str, port: int) -> list[int]:
    """Extract unique positive PIDs listening on the given TCP port from `netstat -ano` output."""
    target = str(port)
    pids: list[int] = []
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP" or parts[3].upper() != "LISTENING":
            continue
        local_addr = parts[1]
        if ":" not in local_addr:
            continue
        _, addr_port = local_addr.rsplit(":", 1)
        if addr_port != target:
            continue
        raw_pid = parts[4]
        if raw_pid.isdigit():
            pid = int(raw_pid)
            if pid > 0 and pid not in pids:
                pids.append(pid)
    return pids


def find_listening_pids(port: int) -> list[int]:
    """Return PIDs currently listening on TCP `port` (IPv4 and IPv6 via `netstat -ano`)."""
    if os.name != "nt":
        return []
    proc = run(["netstat", "-ano"], check=False)
    if proc.returncode != 0:
        return []
    return parse_netstat_listening_pids(proc.stdout, port)


def kill_pids(pids: list[int]) -> None:
    """Force-terminate the given process IDs."""
    for pid in pids:
        if pid <= 0:
            continue
        if os.name == "nt":
            run(["taskkill", "/F", "/PID", str(pid)], check=False)
        else:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass


def resolve_venv_python(cwd: Path, venv_rel: str) -> Path:
    """Resolve `<cwd>/<venv_dir>/Scripts/python.exe` from a venv activate script relative path."""
    rel = Path(venv_rel.replace("\\", "/"))
    if rel.name.lower().startswith("activate"):
        return cwd / rel.parent / "python.exe"
    return cwd / rel / "Scripts" / "python.exe"


def check_venv_django(cwd: Path, venv_rel: str) -> tuple[bool, str]:
    """Verify the venv python.exe exists and can `import django`; return (ok, detail_or_hint)."""
    python_exe = resolve_venv_python(cwd, venv_rel)
    if not python_exe.is_file():
        return (
            False,
            f"Python venv executable not found at {python_exe}. "
            f"Activate/create the venv and run: pip install --no-deps -r requirements.txt",
        )
    proc = run([str(python_exe), "-c", "import django"], cwd=cwd, check=False)
    if proc.returncode != 0:
        raw_err = (proc.stderr or proc.stdout).strip()
        tail = raw_err.splitlines()[-1] if raw_err else f"exit {proc.returncode}"
        return (
            False,
            f"Django is not importable in {python_exe} ({tail}). "
            f"Repair with: {python_exe} -m pip install --no-deps -r requirements.txt",
        )
    return True, str(python_exe)
