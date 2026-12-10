"""Mac SSH builder commands (iOS sync/build, Simulator prep, fixed-port Metro, LAN IP detection)."""
from __future__ import annotations

import shlex
import socket
import subprocess

from runcard.adapters.shell import run
from runcard.adapters.sim_lock import simulator_lock
from runcard.constants import (
    GIT_SSH_REWRITE,
    MAC_ENV_PREFIX,
    MAC_KEYCHAIN_UNLOCK,
    MAC_METRO_PORTS,
    METRO_PORT,
)


def metro_port_for_repo(repo_name: str) -> int:
    """Return the fixed Metro port assigned to a mobile repo (falls back to METRO_PORT)."""
    return MAC_METRO_PORTS.get(repo_name, METRO_PORT)


def detect_local_lan_ip(remote_host: str) -> str | None:
    """Detect local LAN IP routing to remote_host via UDP connect (sends zero packets)."""
    host = remote_host.split("@")[-1].strip()
    if not host:
        return None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect((host, 22))
            ip = sock.getsockname()[0]
            return ip if ip and not ip.startswith("127.") else None
    except OSError:
        return None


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


def build_e2e_prep_cmd(
    card_id: str,
    remote_dir: str,
    branch: str,
    device: str,
    *,
    local_ip: str | None = None,
    metro_port: int = METRO_PORT,
) -> str:
    sim_q = shlex.quote(device)
    b = shlex.quote(branch)
    env_sync = ""
    if local_ip:
        ip_q = shlex.quote(local_ip)
        env_sync = (
            "if [ -f .env ]; then "
            "python3 -c 'import pathlib,re,sys; p=pathlib.Path(\".env\"); "
            "t=p.read_text(encoding=\"utf-8\"); "
            "n=re.sub(r\"http://(?:192\\.168\\.\\d+\\.\\d+|10\\.\\d+\\.\\d+\\.\\d+):\", f\"http://{sys.argv[1]}:\", t); "
            "n!=t and p.write_text(n, encoding=\"utf-8\")' "
            f"{ip_q}; fi && "
        )
    return (
        f"{MAC_ENV_PREFIX} && "
        f"mkdir -p /tmp/e2e-{card_id} && "
        f"(xcrun simctl boot {sim_q} >/dev/null 2>&1 || true) && "
        f"cd {remote_dir} && "
        f"{GIT_SSH_REWRITE} fetch origin >/dev/null && "
        f"git checkout -f -B {b} origin/{b} >/dev/null && "
        f"git reset --hard origin/{b} >/dev/null && "
        f"{env_sync}"
        f"CI=1 RCT_METRO_PORT={metro_port} npx expo run:ios --device {sim_q} --no-bundler > /tmp/e2e-{card_id}/build.log 2>&1; "
        f"BUILD_RC=$?; "
        f"if [ $BUILD_RC -ne 0 ] && ! grep -q 'Build Succeeded' /tmp/e2e-{card_id}/build.log; then "
        f"  tail -n 40 /tmp/e2e-{card_id}/build.log; exit $BUILD_RC; "
        f"fi"
    )


def build_metro_cmd(card_id: str, remote_dir: str, port: int = METRO_PORT) -> str:
    return (
        f"{MAC_ENV_PREFIX} && mkdir -p /tmp/e2e-{card_id} && cd {remote_dir} && "
        f"if ! lsof -iTCP:{port} -sTCP:LISTEN >/dev/null 2>&1; then "
        f"  python3 -c \"import subprocess; "
        f"f=open('/tmp/e2e-{card_id}/metro.log','ab'); "
        f"subprocess.Popen(['npx','expo','start','--dev-client','--port','{port}'],"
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


def kill_remote_metro(ssh_target: str, port: int | None = None) -> None:
    if port is not None:
        cmd = (
            f"{MAC_ENV_PREFIX} && "
            f"PIDS=$(lsof -tiTCP:{port} -sTCP:LISTEN 2>/dev/null); "
            f"[ -n \"$PIDS\" ] && echo \"$PIDS\" | xargs kill 2>/dev/null || true; "
            f"pkill -f '[e]xpo start.*--port {port}' || true"
        )
    else:
        cmd = f"{MAC_ENV_PREFIX} && pkill -f '[e]xpo start' || true"
    ssh_run(ssh_target, cmd, capture=True)


def pull_remote_branch(ssh_target: str, remote_dir: str, branch: str) -> None:
    b = shlex.quote(branch)
    ssh_run(
        ssh_target,
        f"{MAC_ENV_PREFIX} && cd {remote_dir} && {GIT_SSH_REWRITE} fetch origin >/dev/null && "
        f"git checkout -f -B {b} origin/{b} >/dev/null && git reset --hard origin/{b} >/dev/null",
        capture=True,
    )


__all__ = [
    "build_e2e_prep_cmd",
    "build_ios_sync_script",
    "build_metro_cmd",
    "detect_local_lan_ip",
    "kill_remote_metro",
    "launch_ios_app",
    "metro_port_for_repo",
    "pull_remote_branch",
    "run_ios_action",
    "simulator_lock",
    "ssh_run",
]
