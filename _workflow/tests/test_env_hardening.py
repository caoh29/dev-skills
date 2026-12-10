"""Unit tests for Bloque 1 (Environment Hardening): junctions, clean --merged, dev preflight, Mac E2E, ship guard."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import run_card as rc
from runcard.adapters import junctions
from runcard.adapters import mac_ssh
from runcard.adapters import preflight
from runcard.adapters import worktree as wt_adapter
from runcard.commands import dev as dev_cmd
from runcard.commands import ship as ship_cmd
from runcard.constants import CardError, MAC_METRO_PORTS


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        capture_output=True,
        check=True,
    )
    return proc.stdout.strip()


def _make_junction(target: Path, link: Path) -> None:
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


# ----------------------------------------------------------------- 1. Safe junction unlinking & clean --merged


def test_unlink_worktree_junctions_preserves_target_contents(tmp_path):
    target_nm = tmp_path / "main-checkout" / "node_modules"
    target_nm.mkdir(parents=True)
    sentinel_pkg = target_nm / "react" / "index.js"
    sentinel_pkg.parent.mkdir()
    sentinel_pkg.write_text("module.exports = {};\n", encoding="utf-8")

    target_venv = tmp_path / "main-checkout" / "env"
    (target_venv / "Scripts").mkdir(parents=True)
    sentinel_py = target_venv / "Scripts" / "python.exe"
    sentinel_py.write_text("python", encoding="utf-8")

    wt = tmp_path / ".worktrees" / "RECKN-3865-test" / "customer-expo"
    wt.mkdir(parents=True)
    (wt / "src").mkdir()
    (wt / "src" / "app.ts").write_text("export const ok = true;\n", encoding="utf-8")

    link_nm = wt / "node_modules"
    link_env = wt / "env"
    _make_junction(target_nm, link_nm)
    _make_junction(target_venv, link_env)

    assert wt_adapter.is_reparse_or_junction(link_nm) is True
    assert wt_adapter.is_reparse_or_junction(link_env) is True
    assert wt_adapter.is_reparse_or_junction(wt / "src") is False

    unlinked = wt_adapter.unlink_worktree_junctions(wt)
    assert link_nm in unlinked
    assert link_env in unlinked
    assert not link_nm.exists()
    assert not link_env.exists()

    # Target directories and files in the main checkout MUST remain completely intact.
    assert sentinel_pkg.is_file()
    assert sentinel_py.is_file()
    assert (wt / "src" / "app.ts").is_file()


def test_remove_worktree_handles_internal_pnpm_junctions_and_protects_dirty_trees(tmp_path, capsys):
    main_repo = tmp_path / "customer-expo"
    main_repo.mkdir()
    _git(main_repo, "init")
    _git(main_repo, "config", "user.email", "test@example.com")
    _git(main_repo, "config", "user.name", "Test")
    _git(main_repo, "checkout", "-b", "dev")
    (main_repo / "README.md").write_text("base\n", encoding="utf-8")
    (main_repo / ".gitignore").write_text("node_modules/\nenv/\n", encoding="utf-8")
    _git(main_repo, "add", "README.md", ".gitignore")
    _git(main_repo, "commit", "-m", "chore: init")

    main_venv = main_repo / "env"
    (main_venv / "Scripts").mkdir(parents=True)
    venv_sentinel = main_venv / "Scripts" / "python.exe"
    venv_sentinel.write_text("keep-venv", encoding="utf-8")

    # (a) Dirty worktree with force=False must NOT unlink junctions or delete files.
    wt_dirty = tmp_path / ".worktrees" / "RECKN-200-dirty" / "customer-expo"
    wt_dirty.parent.mkdir(parents=True)
    _git(main_repo, "worktree", "add", "-b", "RECKN-200-dirty", str(wt_dirty), "dev")
    _make_junction(main_venv, wt_dirty / "env")
    (wt_dirty / "unsaved.txt").write_text("important wip", encoding="utf-8")

    assert wt_adapter.remove_worktree(main_repo, wt_dirty, force=False) is False
    assert (wt_dirty / "unsaved.txt").is_file()
    assert (wt_dirty / "env").exists()
    assert "skipped dirty worktree" in capsys.readouterr().err

    # (b) Orphan with BOTH an external junction (to main_venv) and an internal pnpm-style junction
    # inside node_modules/react -> node_modules/.pnpm/react@19/node_modules/react cleans cleanly!
    wt_pnpm = tmp_path / ".worktrees" / "RECKN-201-pnpm" / "customer-expo"
    pnpm_target = wt_pnpm / "node_modules" / ".pnpm" / "react@19" / "node_modules" / "react"
    pnpm_target.mkdir(parents=True)
    (pnpm_target / "index.js").write_text("module.exports = {};\n", encoding="utf-8")
    _make_junction(pnpm_target, wt_pnpm / "node_modules" / "react")
    _make_junction(main_venv, wt_pnpm / "env")

    # Before unlinking external `env`, has_external_reparse_points is True.
    assert junctions.has_external_reparse_points(wt_pnpm) is True
    # After unlinking external `env`, only the internal pnpm junction remains -> False (safe to delete).
    wt_adapter.unlink_worktree_junctions(wt_pnpm)
    assert junctions.has_external_reparse_points(wt_pnpm) is False
    # Re-attach external junction and verify full remove_worktree deletes wt_pnpm & preserves main_venv.
    _make_junction(main_venv, wt_pnpm / "env")
    assert wt_adapter.remove_worktree(main_repo, wt_pnpm, force=False) is True
    assert not wt_pnpm.exists()
    assert not wt_pnpm.parent.exists()
    assert venv_sentinel.read_text(encoding="utf-8") == "keep-venv"


def test_clean_merged_sweeps_merged_and_orphans_but_skips_dirty_and_unmerged(tmp_path, capsys):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "--bare", str(origin)], check=True, capture_output=True)

    main_repo = tmp_path / "customer-expo"
    main_repo.mkdir()
    _git(main_repo, "init")
    _git(main_repo, "config", "user.email", "test@example.com")
    _git(main_repo, "config", "user.name", "Test")
    _git(main_repo, "checkout", "-b", "dev")
    (main_repo / "README.md").write_text("base\n", encoding="utf-8")
    (main_repo / ".gitignore").write_text("node_modules/\nenv/\n", encoding="utf-8")
    _git(main_repo, "add", "README.md", ".gitignore")
    _git(main_repo, "commit", "-m", "chore: init")
    _git(main_repo, "remote", "add", "origin", str(origin))
    _git(main_repo, "push", "-u", "origin", "dev")

    main_nm = main_repo / "node_modules"
    main_nm.mkdir()
    nm_sentinel = main_nm / "pkg.txt"
    nm_sentinel.write_text("keep-me", encoding="utf-8")

    wt_root = tmp_path / ".worktrees"
    # 1) Merged & clean worktree
    wt_merged = wt_root / "RECKN-100-merged" / "customer-expo"
    wt_merged.parent.mkdir(parents=True)
    _git(main_repo, "worktree", "add", "-b", "RECKN-100-merged", str(wt_merged), "origin/dev")
    _make_junction(main_nm, wt_merged / "node_modules")

    # 2) Merged & dirty worktree
    wt_dirty = wt_root / "RECKN-101-dirty" / "customer-expo"
    wt_dirty.parent.mkdir(parents=True)
    _git(main_repo, "worktree", "add", "-b", "RECKN-101-dirty", str(wt_dirty), "origin/dev")
    (wt_dirty / "wip.txt").write_text("uncommitted", encoding="utf-8")

    # 3) Unmerged worktree
    wt_unmerged = wt_root / "RECKN-102-wip" / "customer-expo"
    wt_unmerged.parent.mkdir(parents=True)
    _git(main_repo, "worktree", "add", "-b", "RECKN-102-wip", str(wt_unmerged), "origin/dev")
    (wt_unmerged / "feature.txt").write_text("ahead", encoding="utf-8")
    _git(wt_unmerged, "add", "feature.txt")
    _git(wt_unmerged, "commit", "-m", "feat: unmerged work")

    # 4) Orphaned directory (no .git) containing a junction to main node_modules
    wt_orphan = wt_root / "RECKN-103-orphan" / "customer-expo"
    wt_orphan.mkdir(parents=True)
    (wt_orphan / "leftover.txt").write_text("junk", encoding="utf-8")
    _make_junction(main_nm, wt_orphan / "node_modules")

    cfg = {
        "worktrees_root": str(wt_root),
        "projects": {
            "reckn": {
                "repos": [
                    {
                        "name": "customer-expo",
                        "path": str(main_repo),
                        "integration_branch": "dev",
                    }
                ]
            }
        },
    }

    # Dry-run previews everything without mutating disk.
    dry_args = rc.build_parser().parse_args(["clean", "--merged", "--dry-run"])
    assert rc.cmd_clean(dry_args, cfg) == 0
    dry_out = capsys.readouterr().out
    assert "remove merged RECKN-100-merged/customer-expo" in dry_out
    assert "skip RECKN-101-dirty/customer-expo" in dry_out
    assert "keep RECKN-102-wip/customer-expo" in dry_out
    assert "remove orphan RECKN-103-orphan/customer-expo" in dry_out
    assert wt_merged.exists() and wt_orphan.exists()

    # Real run removes merged + orphan (and empty parent folders), skips dirty, keeps unmerged.
    real_args = rc.build_parser().parse_args(["clean", "--merged"])
    assert rc.cmd_clean(real_args, cfg) == 0
    assert not wt_merged.exists()
    assert not wt_merged.parent.exists()
    assert not wt_orphan.exists()
    assert not wt_orphan.parent.exists()
    assert wt_dirty.exists()
    assert wt_unmerged.exists()
    # Main checkout node_modules MUST still be intact!
    assert nm_sentinel.read_text(encoding="utf-8") == "keep-me"


def test_clean_requires_card_id_or_merged(tmp_path):
    cfg = {"worktrees_root": str(tmp_path), "projects": {}}
    args_empty = rc.build_parser().parse_args(["clean"])
    with pytest.raises(CardError, match="Specify a card_id or pass --merged"):
        rc.cmd_clean(args_empty, cfg)

    args_both = rc.build_parser().parse_args(["clean", "3742", "--merged"])
    with pytest.raises(CardError, match="Cannot combine"):
        rc.cmd_clean(args_both, cfg)


# ----------------------------------------------------------------- 2. dev pre-flight


def test_parse_netstat_listening_pids_handles_ipv4_ipv6_and_port_boundaries():
    sample = "\n".join([
        "Conexiones activas",
        "  Proto  Dirección local          Dirección remota        Estado           PID",
        "  TCP    0.0.0.0:8000           0.0.0.0:0              LISTENING       1234",
        "  TCP    127.0.0.1:8000         0.0.0.0:0              LISTENING       5678",
        "  TCP    [::]:8000              [::]:0                 LISTENING       1234",
        "  TCP    0.0.0.0:80001          0.0.0.0:0              LISTENING       9999",
        "  TCP    192.168.40.25:8000     192.168.40.13:51234    ESTABLISHED     4321",
        "  TCP    0.0.0.0:8000           0.0.0.0:0              LISTENING       0",
    ])
    assert preflight.parse_netstat_listening_pids(sample, 8000) == [1234, 5678]
    assert preflight.parse_netstat_listening_pids(sample, 8001) == []


def test_cmd_dev_preflight_blocks_port_collision_and_honors_kill_port(tmp_path, monkeypatch):
    backend = tmp_path / "reckn-backend"
    backend.mkdir()
    cfg = {
        "worktrees_root": str(tmp_path / ".worktrees"),
        "projects": {"reckn": {"repos": [{"name": "reckn-backend", "path": str(backend)}]}},
    }
    monkeypatch.setattr(dev_cmd, "check_venv_django", lambda _cwd, _venv: (True, "ok"))
    monkeypatch.setattr(dev_cmd, "find_listening_pids", lambda port: [4444, 5555] if port == 8000 else [])

    # Without --kill-port: fails fast with actionable error naming PIDs and flags.
    args_block = rc.build_parser().parse_args(["dev", "reckn", "--only", "api", "--no-docker"])
    with pytest.raises(CardError, match=r"4444, 5555.*--kill-port.*--port 8001"):
        rc.cmd_dev(args_block, cfg)

    # With --kill-port: kills PIDs and launches WT tabs.
    killed: list[list[int]] = []
    launched: list[list[tuple[str, Path, str]]] = []
    monkeypatch.setattr(dev_cmd, "kill_pids", lambda pids: killed.append(pids))
    monkeypatch.setattr(dev_cmd, "launch_wt", lambda tabs: launched.append(tabs))

    args_kill = rc.build_parser().parse_args(["dev", "reckn", "--only", "api", "--no-docker", "--kill-port"])
    assert rc.cmd_dev(args_kill, cfg) == 0
    assert killed == [[4444, 5555]]
    assert len(launched) == 1


def test_cmd_dev_preflight_blocks_missing_django_venv_and_skips_on_dry_run(tmp_path, monkeypatch):
    backend = tmp_path / "reckn-backend"
    backend.mkdir()
    cfg = {
        "worktrees_root": str(tmp_path / ".worktrees"),
        "projects": {"reckn": {"repos": [{"name": "reckn-backend", "path": str(backend)}]}},
    }
    monkeypatch.setattr(dev_cmd, "find_listening_pids", lambda _port: [])

    # Dry-run skips pre-flight even when venv does not exist.
    dry_args = rc.build_parser().parse_args(["dev", "reckn", "--only", "api", "--dry-run"])
    assert rc.cmd_dev(dry_args, cfg) == 0

    # Real run fails fast when env\Scripts\python.exe is missing.
    real_args = rc.build_parser().parse_args(["dev", "reckn", "--only", "api", "--no-docker"])
    with pytest.raises(CardError, match=r"pip install --no-deps -r requirements\.txt"):
        rc.cmd_dev(real_args, cfg)


# ----------------------------------------------------------------- 3. Deterministic Mac Mini E2E


def test_mac_e2e_prep_clean_sync_env_ip_update_and_fixed_metro_ports(tmp_path):
    prep = mac_ssh.build_e2e_prep_cmd(
        "3865",
        "~/camilo/reckn-host-app",
        "RECKN-3865-payout",
        "iPhone 16 Pro",
        local_ip="192.168.40.25",
        metro_port=8082,
    )
    assert "pull --ff-only" not in prep
    assert "git checkout -f -B RECKN-3865-payout origin/RECKN-3865-payout" in prep
    assert "git reset --hard origin/RECKN-3865-payout" in prep
    assert "RCT_METRO_PORT=8082 npx expo run:ios" in prep
    assert "192.168.40.25" in prep

    # Extract and execute the embedded python3 one-liner against a real temp .env file.
    m = re.search(r"python3 -c '([^']+)'", prep)
    assert m is not None
    env_file = tmp_path / ".env"
    env_file.write_text(
        "EXPO_PUBLIC_API_URL=http://192.168.40.99:8000/api\n"
        "ALT_URL=http://10.0.0.8:8001/ws\n"
        "PROD_URL=https://api.reckn.io/v1\n",
        encoding="utf-8",
    )
    subprocess.run([sys.executable, "-c", m.group(1), "192.168.40.25"], cwd=str(tmp_path), check=True)
    updated = env_file.read_text(encoding="utf-8")
    assert "EXPO_PUBLIC_API_URL=http://192.168.40.25:8000/api" in updated
    assert "ALT_URL=http://192.168.40.25:8001/ws" in updated
    assert "PROD_URL=https://api.reckn.io/v1" in updated

    # Fixed per-app Metro ports prevent customer-expo and reckn-host-app collisions.
    assert MAC_METRO_PORTS == {
        "customer-expo": 8081,
        "reckn-host-app": 8082,
        "888buyer-frontend": 8083,
    }
    assert mac_ssh.metro_port_for_repo("customer-expo") == 8081
    assert mac_ssh.metro_port_for_repo("reckn-host-app") == 8082
    assert mac_ssh.metro_port_for_repo("888buyer-frontend") == 8083

    metro_host = mac_ssh.build_metro_cmd("3865", "~/camilo/reckn-host-app", port=8082)
    assert "mkdir -p /tmp/e2e-3865" in metro_host
    assert "lsof -iTCP:8082 -sTCP:LISTEN" in metro_host
    assert "'--port','8082'" in metro_host

    prompt = rc.build_e2e_prompt(
        "3865",
        "RECKN-3865-payout",
        "reckn-host-app",
        "appxcaleair@192.168.40.13",
        "iPhone 16 Pro",
        "1. Open payout screen",
        tmp_path / "ev",
        metro_port=8082,
    )
    assert "Metro port 8082" in prompt

    # Port-scoped kill targets only that app's Metro port, is zsh-safe, and avoids pkill self-match.
    captured_cmds: list[str] = []
    original_ssh_run = mac_ssh.ssh_run
    try:
        mac_ssh.ssh_run = lambda _target, cmd, **_kw: captured_cmds.append(cmd)  # type: ignore[assignment]
        mac_ssh.kill_remote_metro("appxcaleair@192.168.40.13", port=8082)
    finally:
        mac_ssh.ssh_run = original_ssh_run
    assert len(captured_cmds) == 1
    assert "lsof -tiTCP:8082" in captured_cmds[0]
    assert 'echo "$PIDS" | xargs kill' in captured_cmds[0]
    assert "[e]xpo start.*--port 8082" in captured_cmds[0]


# ----------------------------------------------------------------- 4. Multi-repo ship partial guard


def test_cmd_ship_blocks_partial_multi_repo_prs_unless_allow_partial(monkeypatch, tmp_path, capsys):
    be = tmp_path / "reckn-backend"
    fe = tmp_path / "customer-expo"
    be.mkdir()
    fe.mkdir()
    repos = [
        {"name": "reckn-backend", "path": str(be), "integration_branch": "dev", "pr_target": "dev"},
        {"name": "customer-expo", "path": str(fe), "integration_branch": "dev", "pr_target": "dev"},
    ]
    cfg = {
        "worktrees_root": str(tmp_path / ".worktrees"),
        "projects": {
            "reckn": {
                "odoo_project_id": 2,
                "odoo_project_name": "Reck'N",
                "branch_prefix": "RECKN",
                "repos": repos,
            }
        },
    }
    monkeypatch.setattr(
        ship_cmd,
        "resolve_card_branch_and_repos",
        lambda *_a, **_kw: (
            "reckn",
            cfg["projects"]["reckn"],
            tmp_path,
            tmp_path / "01-3865-builder.md",
            None,
            "RECKN-3865-multi",
            repos,
        ),
    )

    def _fake_view_pr(repo_path: Path, _branch: str, _fields: str):
        if repo_path == be:
            return {
                "number": 42,
                "url": "https://github.com/org/reckn-backend/pull/42",
                "state": "OPEN",
                "isDraft": False,
                "baseRefName": "dev",
                "statusCheckRollup": [],
            }
        return None

    monkeypatch.setattr(ship_cmd, "view_pr", _fake_view_pr)

    args_strict = rc.build_parser().parse_args(["ship", "3865", "--dry-run"])
    assert rc.cmd_ship(args_strict, cfg) == 1
    err = capsys.readouterr().err
    assert "[ship] blocked: missing PR(s) for customer-expo" in err
    assert "run-card pr 3865" in err
    assert "--allow-partial" in err

    args_partial = rc.build_parser().parse_args(["ship", "3865", "--allow-partial", "--dry-run"])
    assert rc.cmd_ship(args_partial, cfg) == 0
