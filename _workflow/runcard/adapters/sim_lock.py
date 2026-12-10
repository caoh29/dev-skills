"""File-based concurrency lock serializing parallel E2E runs targeting the same iOS Simulator."""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from runcard.constants import SIMULATOR_LOCK_POLL_SEC


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        proc = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], text=True, capture_output=True, check=False)
        return str(pid) in proc.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


@contextmanager
def simulator_lock(
    device_name: str,
    lock_dir: Path | None = None,
    poll_sec: float = SIMULATOR_LOCK_POLL_SEC,
) -> Iterator[Path]:
    """Serialize E2E runs targeting the same iOS Simulator so parallel cards queue cleanly instead of colliding."""
    base = lock_dir or Path(tempfile.gettempdir())
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", device_name or "default")
    lock_file = base / f"run-card-sim-{safe}.lock"
    announced = False
    while True:
        if lock_file.exists():
            raw = lock_file.read_text(encoding="utf-8", errors="replace").strip()
            if raw.isdigit() and _pid_alive(int(raw)) and int(raw) != os.getpid():
                if not announced:
                    print(f"[e2e] waiting for Simulator '{device_name}' lock (held by PID {raw})...")
                    announced = True
                time.sleep(poll_sec)
                continue
            lock_file.unlink(missing_ok=True)
        lock_file.write_text(str(os.getpid()), encoding="utf-8")
        break
    try:
        yield lock_file
    finally:
        lock_file.unlink(missing_ok=True)
