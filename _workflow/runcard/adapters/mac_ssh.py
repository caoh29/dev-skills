"""Mac SSH builder commands (iOS sync/build, Simulator prep, Metro) and simulator concurrency lock."""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from runcard.adapters.shell import run
from runcard.constants import (
    GIT_SSH_REWRITE,
    MAC_ENV_PREFIX,
    MAC_KEYCHAIN_UNLOCK,
    METRO_PORT,
    SIMULATOR_LOCK_POLL_SEC,
)


def build_ios_sync_script(remote_dir: str, branch: str) -> str:
    b = shlex.quote(branch)
    return (
        f"{MAC_ENV_PREFIX} && "
        f"cd {remote_dir} && "
        f"OLD=$(git rev-parse HEAD) && "
        f"{GIT_SSH_REWRITE} fetch origin >/dev/null && "
        f"(git checkout {b} >/dev/null || git checkout -b {b} origin/{b} >/dev/null) && "
        f"{GIT_SSH_REWRITE} pull --ff-only origin {b} >/dev/null && "
        f"NEW=$(git rev-parse HEAD) && "
        f'git diff --name-only "$OLD" "$NEW"'
    )


def build_e2e_prep_cmd(card_id: str, remote_dir: str, branch: str, device: str) -> str:
    sim_q = shlex.quote(device)
    b = shlex.quote(branch)
    return (
        f"{MAC_ENV_PREFIX} && "
        f"mkdir -p /tmp/e2e-{card_id} && "
        f"(xcrun simctl boot {sim_q} >/dev/null 2>&1 || true) && "
        f"cd {remote_dir} && "
        f"{GIT_SSH_REWRITE} fetch origin >/dev/null && "
        f"(git checkout {b} >/dev/null || git checkout -b {b} origin/{b} >/dev/null) && "
        f"{GIT_SSH_REWRITE} pull --ff-only origin {b} >/dev/null && "
        f"CI=1 npx expo run:ios --device {sim_q} --no-bundler > /tmp/e2e-{card_id}/build.log 2>&1; "
        f"BUILD_RC=$?; "
        f"if [ $BUILD_RC -ne 0 ] && ! grep -q 'Build Succeeded' /tmp/e2e-{card_id}/build.log; then "
        f"  tail -n 40 /tmp/e2e-{card_id}/build.log; exit $BUILD_RC; "
        f"fi"
    )


def build_metro_cmd(card_id: str, remote_dir: str) -> str:
    return (
        f"{MAC_ENV_PREFIX} && cd {remote_dir} && "
        f"if ! lsof -iTCP:{METRO_PORT} -sTCP:LISTEN >/dev/null 2>&1; then "
        f"  python3 -c \"import subprocess; "
        f"f=open('/tmp/e2e-{card_id}/metro.log','ab'); "
        f"subprocess.Popen(['npx','expo','start','--dev-client','--port','{METRO_PORT}'],"
        f"stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True,close_fds=True)\"; "
        f"  sleep 3; "
        f"fi"
    )


def ssh_run(
    ssh_target: str,
    remote_cmd: str,
    *,
    tty: bool = False,
    capture: bool = True,
) -> subprocess.CompletedProcess[str]:
    argv = ["ssh"]
    if tty:
        argv.append("-t")
    argv.extend(["-o", "BatchMode=yes", ssh_target, remote_cmd])
    return run(argv, check=False, capture=capture)


def run_ios_action(ssh_target: str, remote_dir: str, action: str) -> int:
    if action == "native":
        proc = ssh_run(
            ssh_target,
            f"{MAC_ENV_PREFIX} && cd {remote_dir} && pnpm install && pnpm prebuild",
            capture=False,
        )
        return proc.returncode
    if action == "install":
        proc = ssh_run(
            ssh_target,
            f"{MAC_ENV_PREFIX} && cd {remote_dir} && pnpm install",
            capture=False,
        )
        return proc.returncode
    print("[ios] JS-only change (skipping pnpm install / prebuild)")
    return 0


def launch_ios_app(ssh_target: str, remote_dir: str) -> int:
    # Interactive TTY so macOS keychain unlock (avoids codesign errSecInternalComponent)
    # and Expo's iPhone device picker both work right from Windows.
    proc = ssh_run(
        ssh_target,
        f"{MAC_ENV_PREFIX} && cd {remote_dir} && {MAC_KEYCHAIN_UNLOCK} && pnpm ios",
        tty=True,
        capture=False,
    )
    return proc.returncode


def kill_remote_metro(ssh_target: str) -> None:
    ssh_run(ssh_target, f"{MAC_ENV_PREFIX} && pkill -f 'expo start' || true", capture=True)


def pull_remote_branch(ssh_target: str, remote_dir: str, branch: str) -> None:
    ssh_run(
        ssh_target,
        f"{MAC_ENV_PREFIX} && cd {remote_dir} && {GIT_SSH_REWRITE} pull --ff-only origin {shlex.quote(branch)}",
        capture=True,
    )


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
