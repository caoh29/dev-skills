#!/usr/bin/env python3
"""Deterministic test runner for reckn-backend.

Guards against the 3 recurring local test failures:
  1. Redis down on 127.0.0.1:6379 (causes 87-min timeouts vs 16-min runs) -> checks TCP
     and optionally runs `docker compose up -d` before starting.
  2. TransactionTestCase suites flushing seeds before normal TestCase suites ->
     dynamically partitions requested labels into (normal, transactional) and runs
     transactional suites last.
  3. Two test processes colliding on the same remote TEST_DATABASE_NAME -> uses a
     per-DB lock file with live-PID check.

Usage:
    python _workflow/test_reckn.py apps.marketplace apps.orders
    python _workflow/test_reckn.py --card 3745 apps.marketplace
    python _workflow/test_reckn.py --dry-run apps.dues apps.orders
"""
from __future__ import annotations

import argparse
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

HERE = Path(__file__).resolve().parent
DEFAULT_REPO = Path("C:/Users/crono/GIT/appxcale/reckn-backend")
DEFAULT_WORKTREES = Path("C:/Users/crono/GIT/appxcale/.worktrees")
TX_PATTERN = re.compile(r"\bTransactionTestCase\b")


def is_port_open(host: str = "127.0.0.1", port: int = 6379, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        proc = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            text=True,
            capture_output=True,
            check=False,
        )
        return str(pid) in proc.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


@contextmanager
def test_db_lock(db_name: str, lock_dir: Path | None = None) -> Iterator[Path]:
    """Prevent two local test runs from colliding on the same remote TEST_DATABASE_NAME."""
    base = lock_dir or Path(tempfile.gettempdir())
    safe_db = re.sub(r"[^A-Za-z0-9_.-]+", "_", db_name or "default")
    lock_file = base / f"reckn-test-{safe_db}.lock"

    if lock_file.exists():
        raw = lock_file.read_text(encoding="utf-8", errors="replace").strip()
        if raw.isdigit() and _pid_alive(int(raw)):
            raise RuntimeError(
                f"Another test_reckn run (PID {raw}) holds the lock for TEST_DATABASE_NAME={db_name or 'default'}. "
                f"Wait for it to finish or remove {lock_file} if stale."
            )
        lock_file.unlink(missing_ok=True)

    lock_file.write_text(str(os.getpid()), encoding="utf-8")
    try:
        yield lock_file
    finally:
        lock_file.unlink(missing_ok=True)


def label_to_path(repo_dir: Path, label: str) -> Path | None:
    """Resolve a dotted Django test label to a file or directory under repo_dir."""
    parts = label.split(".")
    for cut in range(len(parts), 0, -1):
        rel = Path(*parts[:cut])
        py_file = repo_dir / f"{rel}.py"
        if py_file.is_file():
            return py_file
        pkg_dir = repo_dir / rel
        if pkg_dir.is_dir():
            return pkg_dir
    return None


def file_uses_transaction_testcase(path: Path) -> bool:
    try:
        return bool(TX_PATTERN.search(path.read_text(encoding="utf-8", errors="replace")))
    except OSError:
        return False


def partition_test_labels(repo_dir: Path, labels: list[str]) -> tuple[list[str], list[str]]:
    """Split Django test labels into (normal_labels, transactional_labels).

    If a label points to a directory containing both normal and TransactionTestCase test
    modules, expands that directory into individual dotted module labels so transactional
    modules always run last.
    """
    normal: list[str] = []
    transactional: list[str] = []

    for label in labels:
        target = label_to_path(repo_dir, label)
        if target is None:
            normal.append(label)
            continue

        if target.is_file():
            if file_uses_transaction_testcase(target):
                transactional.append(label)
            else:
                normal.append(label)
            continue

        # Directory: scan test*.py modules inside it.
        test_files = sorted(p for p in target.rglob("test*.py") if p.is_file())
        if not test_files:
            normal.append(label)
            continue

        tx_files = [p for p in test_files if file_uses_transaction_testcase(p)]
        if not tx_files:
            normal.append(label)
            continue
        if len(tx_files) == len(test_files):
            transactional.append(label)
            continue

        for p in test_files:
            dotted = ".".join(p.relative_to(repo_dir).with_suffix("").parts)
            if p in tx_files:
                transactional.append(dotted)
            else:
                normal.append(dotted)

    return normal, transactional


def resolve_repo_dir(repo_arg: Path | None, card_id: str | None) -> Path:
    if repo_arg:
        return repo_arg
    if card_id and DEFAULT_WORKTREES.exists():
        for d in sorted(DEFAULT_WORKTREES.iterdir(), reverse=True):
            if d.is_dir() and (f"-{card_id}-" in d.name or d.name.startswith(f"{card_id}-")):
                candidate = d / "reckn-backend"
                if candidate.is_dir():
                    return candidate
    return DEFAULT_REPO


def ensure_redis(repo_dir: Path, host: str, port: int, auto_start: bool, dry_run: bool) -> None:
    if is_port_open(host, port):
        print(f"[redis] OK on {host}:{port}")
        return
    if not auto_start:
        raise RuntimeError(f"Redis is not reachable on {host}:{port} (start docker compose up -d first)")
    if dry_run:
        print(f"[dry-run] Redis down on {host}:{port}; would run `docker compose up -d` in {repo_dir}")
        return
    print(f"[redis] down on {host}:{port}; running `docker compose up -d` in {repo_dir}")
    proc = subprocess.run(["docker", "compose", "up", "-d"], cwd=str(repo_dir), check=False)
    if proc.returncode != 0:
        raise RuntimeError("docker compose up -d failed")
    for _ in range(10):
        if is_port_open(host, port):
            print(f"[redis] ready on {host}:{port}")
            return
        time.sleep(0.5)
    raise RuntimeError(f"Redis still not reachable on {host}:{port} after docker compose up -d")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deterministic Django test runner for reckn-backend.")
    p.add_argument("labels", nargs="+", help="Django test labels (e.g. apps.marketplace apps.orders)")
    p.add_argument("--repo", type=Path, help="Path to reckn-backend checkout/worktree")
    p.add_argument("--card", help="Optional card ID to auto-select its worktree under .worktrees/")
    p.add_argument("--db", help="TEST_DATABASE_NAME override (default: inherit env)")
    p.add_argument("--no-keepdb", action="store_true", help="Omit --keepdb")
    p.add_argument("--no-start-redis", action="store_true", help="Fail instead of starting docker compose when Redis is down")
    p.add_argument("--redis-host", default="127.0.0.1")
    p.add_argument("--redis-port", type=int, default=6379)
    p.add_argument("--dry-run", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    repo_dir = resolve_repo_dir(args.repo, args.card)
    py_exe = repo_dir / "env" / "Scripts" / "python.exe"
    if not py_exe.exists():
        py_exe = DEFAULT_REPO / "env" / "Scripts" / "python.exe"

    try:
        ensure_redis(repo_dir, args.redis_host, args.redis_port, auto_start=not args.no_start_redis, dry_run=args.dry_run)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    normal, transactional = partition_test_labels(repo_dir, args.labels)
    phases: list[tuple[str, list[str]]] = []
    if normal:
        phases.append(("normal", normal))
    if transactional:
        phases.append(("transactional", transactional))

    env = os.environ.copy()
    if args.db:
        env["TEST_DATABASE_NAME"] = args.db
    db_name = env.get("TEST_DATABASE_NAME", "default")
    keepdb = [] if args.no_keepdb else ["--keepdb"]

    print(f"[test-reckn] repo={repo_dir} db={db_name} phases={[(name, len(lbls)) for name, lbls in phases]}")
    if args.dry_run:
        for name, lbls in phases:
            print(f"[dry-run] ({name}) {py_exe} manage.py test {' '.join(lbls)} {' '.join(keepdb)} --noinput")
        return 0

    try:
        with test_db_lock(db_name):
            for name, lbls in phases:
                cmd = [str(py_exe), "manage.py", "test", *lbls, *keepdb, "--noinput"]
                print(f"[test-reckn] running {name} phase ({len(lbls)} label(s))...")
                proc = subprocess.run(cmd, cwd=str(repo_dir), env=env, check=False)
                if proc.returncode != 0:
                    return proc.returncode
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
