"""Unit tests for run_card.py."""
from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

import pytest

import run_card as rc
from runcard.adapters import github as github_adapter
from runcard.adapters import shell as shell_adapter
from runcard.commands import e2e as e2e_cmd
from runcard.commands import ios as ios_cmd
from runcard.commands import ship as ship_cmd


# ----------------------------------------------------------------- helpers

def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        capture_output=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "chore: initial commit")
    return repo


# ----------------------------------------------------------------- discovery & decisions

def test_find_card_prompt_picks_newest_batch_and_role(tmp_path):
    old_batch = tmp_path / "reckn-2026-11-20"
    new_batch = tmp_path / "reckn-2026-11-25-entertainer"
    old_batch.mkdir()
    new_batch.mkdir()

    (old_batch / "01-3742-tiles-planner.md").write_text("old", encoding="utf-8")
    new_planner = new_batch / "02-3742-category-tiles-planner.md"
    new_builder = new_batch / "02-3742-category-tiles-builder.md"
    single = new_batch / "01-3741-welcome-video.md"
    new_planner.write_text("planner", encoding="utf-8")
    new_builder.write_text("builder", encoding="utf-8")
    single.write_text("single", encoding="utf-8")

    batch, path = rc.find_card_prompt(tmp_path, "3742", role="planner")
    assert batch == new_batch
    assert path == new_planner

    batch, path = rc.find_card_prompt(tmp_path, "3742", role="builder")
    assert batch == new_batch
    assert path == new_builder

    # Single-file prompt works for both planner and builder lookups.
    _, p_single = rc.find_card_prompt(tmp_path, "3741", role="planner")
    _, b_single = rc.find_card_prompt(tmp_path, "3741", role="builder")
    assert p_single == single
    assert b_single == single


def test_parse_decision_file_extracts_branch_and_ignores_negated_repos(tmp_path):
    dec = tmp_path / "3742.md"
    dec.write_text(
        "# RECKN-3742 decision\n\n"
        "Branch: `RECKN-3742-category-tiles` (reckn-backend, customer-expo; no reckn-host-app branch)\n"
        "Base: reckn-backend `origin/dev` @ `f26f1390` · customer-expo `origin/dev` @ `fef09804`\n",
        encoding="utf-8",
    )
    parsed = rc.parse_decision_file(
        dec,
        known_repos=["reckn-backend", "dashboard", "reckn-host-app", "customer-expo"],
    )
    assert parsed["branch"] == "RECKN-3742-category-tiles"
    assert parsed["repos"] == ["reckn-backend", "customer-expo"]


def test_resolve_target_repos_prefers_table_over_boilerplate():
    project_cfg = {
        "repos": [
            {"name": "reckn-backend"},
            {"name": "dashboard"},
            {"name": "reckn-host-app"},
            {"name": "customer-expo"},
        ]
    }
    prompt_text = (
        "| Repo | Branch |\n"
        "|---|---|\n"
        "| `reckn-backend` | `dev` |\n"
        "| `customer-expo` | `dev` |\n"
        "\n"
        "dashboard and reckn-host-app carry pnpm-lock.yaml.\n"
    )
    repos = rc.resolve_target_repos(project_cfg, prompt_text=prompt_text)
    assert [r["name"] for r in repos] == ["reckn-backend", "customer-expo"]


def test_build_fails_loudly_when_decision_file_is_missing(tmp_path):
    batch = tmp_path / "prompts" / "reckn-2026-11-25-entertainer"
    batch.mkdir(parents=True)
    (batch / "02-3742-category-tiles-builder.md").write_text("builder", encoding="utf-8")

    cfg = {
        "prompts_root": str(tmp_path / "prompts"),
        "worktrees_root": str(tmp_path / "wt"),
        "runtimes": {"agy": {"cmd": "agy"}},
        "projects": {
            "reckn": {
                "branch_prefix": "RECKN",
                "repos": [{"name": "reckn-backend", "path": str(tmp_path / "r"), "integration_branch": "dev", "pr_target": "dev"}],
            }
        },
    }
    args = rc.build_parser().parse_args(["build", "3742", "--dry-run"])
    with pytest.raises(rc.CardError, match="Missing decision record"):
        rc.cmd_build(args, cfg)


# ----------------------------------------------------------------- quality gate

def test_quality_gate_passes_when_red_files_untouched_and_tree_clean(tmp_path):
    repo = _init_repo(tmp_path)
    (repo / "test_feature.py").write_text("def test_x(): assert False\n", encoding="utf-8")
    _git(repo, "add", "test_feature.py")
    _git(repo, "commit", "-m", "test(core): pin feature behaviour (RECKN-3742)")

    (repo / "feature.py").write_text("def x(): return True\n", encoding="utf-8")
    _git(repo, "add", "feature.py")
    _git(repo, "commit", "-m", "feat(core): implement feature (RECKN-3742)")

    result = rc.check_worktree_gate("reckn-backend", repo, card_id="3742", branch_prefix="RECKN")
    assert result.passed is True
    assert result.commits_after_red == 1
    assert result.modified_red_files == []
    assert result.dirty_files == []


def test_quality_gate_fails_when_red_test_file_is_modified(tmp_path):
    repo = _init_repo(tmp_path)
    (repo / "test_feature.py").write_text("def test_x(): assert False\n", encoding="utf-8")
    _git(repo, "add", "test_feature.py")
    _git(repo, "commit", "-m", "test(core): pin feature (RECKN-3742)")

    (repo / "test_feature.py").write_text("def test_x(): assert True\n", encoding="utf-8")
    _git(repo, "add", "test_feature.py")
    _git(repo, "commit", "-m", "fix(core): weaken test (RECKN-3742)")

    result = rc.check_worktree_gate("reckn-backend", repo, card_id="3742", branch_prefix="RECKN")
    assert result.passed is False
    assert result.modified_red_files == ["test_feature.py"]
    assert any("modified after RED commit" in e for e in result.errors)


def test_quality_gate_fails_when_working_tree_is_dirty(tmp_path):
    repo = _init_repo(tmp_path)
    (repo / "test_feature.py").write_text("def test_x(): assert False\n", encoding="utf-8")
    _git(repo, "add", "test_feature.py")
    _git(repo, "commit", "-m", "test(core): pin feature (RECKN-3742)")

    (repo / "feature.py").write_text("def x(): return True\n", encoding="utf-8")
    _git(repo, "add", "feature.py")
    _git(repo, "commit", "-m", "feat(core): implement feature (RECKN-3742)")

    (repo / "untracked.tmp").write_text("dirty\n", encoding="utf-8")

    result = rc.check_worktree_gate("reckn-backend", repo, card_id="3742", branch_prefix="RECKN")
    assert result.passed is False
    assert result.dirty_files
    assert any("dirty" in e for e in result.errors)


# ----------------------------------------------------------------- iOS classifier

@pytest.mark.parametrize(
    "files,force_native,expected",
    [
        (["src/screens/Home.tsx", "assets/icon.png"], False, "reload"),
        ([], False, "reload"),
        (["package.json", "src/App.tsx"], False, "install"),
        (["pnpm-lock.yaml"], False, "install"),
        (["app.json", "package.json"], False, "native"),
        (["app.config.ts"], False, "native"),
        (["ios/Podfile"], False, "native"),
        (["plugins/withCustom.js"], False, "native"),
        (["eas.json"], False, "native"),
        (["src/screens/Home.tsx"], True, "native"),
    ],
)
def test_classify_ios_changes(files, force_native, expected):
    assert rc.classify_ios_changes(files, force_native=force_native) == expected


# ----------------------------------------------------------------- runtime command builder

def test_build_runtime_command_variants(tmp_path):
    prompt = tmp_path / "02-3742-builder.md"
    primary = tmp_path / "wt" / "reckn-backend"
    secondary = tmp_path / "wt" / "customer-expo"

    # agy headless
    argv, env = rc.build_runtime_command(
        "agy", {"cmd": "agy"}, prompt, primary, [secondary], interactive=False
    )
    assert argv[:4] == ["agy", "--dangerously-skip-permissions", "--add-dir", str(secondary)]
    assert argv[4] == "-p"
    assert str(prompt) in argv[5]
    assert env == {}

    # agy interactive
    argv, _ = rc.build_runtime_command(
        "agy", {"cmd": "agy"}, prompt, primary, [], interactive=True
    )
    assert argv[:2] == ["agy", "-i"]

    # claude-max headless
    argv, env = rc.build_runtime_command(
        "claude-max", {"cmd": "claude"}, prompt, primary, [secondary], interactive=False
    )
    assert argv[:6] == ["claude", "-p", "--permission-mode", "auto", "--add-dir", str(secondary)]
    assert env == {}

    # claude-pro expands CLAUDE_CONFIG_DIR
    argv, env = rc.build_runtime_command(
        "claude-pro",
        {"cmd": "claude", "env": {"CLAUDE_CONFIG_DIR": "~/.claude-personal"}},
        prompt,
        primary,
        [],
        interactive=True,
    )
    assert argv[0] == "claude"
    assert "-p" not in argv
    assert env["CLAUDE_CONFIG_DIR"] == os.path.expanduser("~/.claude-personal")
    assert not env["CLAUDE_CONFIG_DIR"].startswith("~")

    # opencode headless & interactive
    argv, _ = rc.build_runtime_command(
        "opencode", {"cmd": "opencode"}, prompt, primary, [], interactive=False, resume_note="continue"
    )
    assert argv == ["opencode", "run", "--file", str(prompt), "--auto", "continue"]

    argv, _ = rc.build_runtime_command(
        "opencode", {"cmd": "opencode"}, prompt, primary, [], interactive=True
    )
    assert argv == ["opencode", str(primary)]


def test_resolve_dev_services_defaults_and_filters():
    assert rc.resolve_dev_services("reckn", None) == ["api", "worker", "beat"]
    assert rc.resolve_dev_services("reckn", "backend") == ["api", "worker", "beat"]
    assert rc.resolve_dev_services("reckn", "all") == ["api", "worker", "beat", "dashboard"]
    assert rc.resolve_dev_services("reckn", "api,dashboard") == ["api", "dashboard"]
    assert rc.resolve_dev_services("nomina", "backend") == ["backend"]
    assert rc.resolve_dev_services("buyer", None) == ["backend", "web"]
    with pytest.raises(rc.CardError):
        rc.resolve_dev_services("reckn", "unknown-svc")


def test_build_dev_launch_plan_respects_migrate_and_no_docker(tmp_path):
    cfg = {
        "worktrees_root": str(tmp_path / ".worktrees"),
        "projects": {
            "reckn": {
                "repos": [
                    {"name": "reckn-backend", "path": str(tmp_path / "reckn-backend")},
                    {"name": "dashboard", "path": str(tmp_path / "dashboard")},
                ]
            }
        },
    }
    docker_dirs, tabs = rc.build_dev_launch_plan(cfg, "reckn", only_arg="api,worker", migrate=True)
    assert docker_dirs == [tmp_path / "reckn-backend"]
    assert [t[0] for t in tabs] == ["reckn:api", "reckn:worker"]
    assert "python manage.py migrate" in tabs[0][2]
    assert "runserver 0.0.0.0:8000" in tabs[0][2]
    assert "celery -A Reckn worker --pool=solo" in tabs[1][2]

    docker_dirs_dash, tabs_dash = rc.build_dev_launch_plan(cfg, "reckn", only_arg="dashboard")
    assert docker_dirs_dash == []
    assert tabs_dash == [("reckn:dashboard", tmp_path / "dashboard", "pnpm start")]

    wt_args = rc.build_wt_args(tabs)
    # Semicolons must appear ONLY as standalone tab separators, never embedded inside command args.
    assert wt_args.count(";") == 1
    assert all(";" not in a for a in wt_args if a != ";")
    assert "-EncodedCommand" in wt_args


def test_hydrate_worktree_copies_env_and_links_venv(tmp_path):
    main_repo = tmp_path / "main"
    wt = tmp_path / "wt"
    (main_repo / "env" / "Scripts").mkdir(parents=True)
    (main_repo / "env" / "Scripts" / "python.exe").write_text("fake", encoding="utf-8")
    (main_repo / ".env").write_text("DEBUG=1\n", encoding="utf-8")
    wt.mkdir()

    hydrated = rc.hydrate_worktree(main_repo, wt)
    assert ".env" in hydrated
    assert "env (junction)" in hydrated
    assert (wt / ".env").read_text(encoding="utf-8") == "DEBUG=1\n"
    assert (wt / "env" / "Scripts" / "python.exe").exists()

    # Updating main .env with a newer mtime refreshes the worktree copy.
    (main_repo / ".env").write_text("DEBUG=2\n", encoding="utf-8")
    newer = (wt / ".env").stat().st_mtime + 5
    os.utime(main_repo / ".env", (newer, newer))
    assert ".env" in rc.hydrate_worktree(main_repo, wt)
    assert (wt / ".env").read_text(encoding="utf-8") == "DEBUG=2\n"


def test_resolve_ios_repos_single_and_multi():
    mac_repos = {
        "customer-expo": "~/camilo/customer-expo",
        "reckn-host-app": "~/camilo/reckn-host-app",
        "888buyer-frontend": "~/camilo/888buyer-frontend",
    }
    assert rc.resolve_ios_repos(mac_repos, ["reckn-backend", "customer-expo"], None) == ["customer-expo"]
    assert rc.resolve_ios_repos(mac_repos, ["reckn-backend", "customer-expo", "reckn-host-app"], None) == [
        "customer-expo",
        "reckn-host-app",
    ]
    assert rc.resolve_ios_repos(mac_repos, ["reckn-backend"], "reckn-host-app,customer-expo") == [
        "reckn-host-app",
        "customer-expo",
    ]
    with pytest.raises(rc.CardError):
        rc.resolve_ios_repos(mac_repos, ["reckn-backend"], "unknown-app")


def test_cmd_ios_spawns_wt_tabs_per_repo(monkeypatch, tmp_path):
    cfg = {
        "worktrees_root": str(tmp_path / ".worktrees"),
        "mac_builder": {
            "user": "appxcaleair",
            "host": "192.168.40.13",
            "repos": {"customer-expo": "~/camilo/customer-expo", "reckn-host-app": "~/camilo/reckn-host-app"},
        },
        "projects": {},
    }
    monkeypatch.setattr(ios_cmd, "find_branch_for_card", lambda _cfg, _cid: ("RECKN-3742-category-tiles", ["customer-expo"]))
    monkeypatch.setattr(shell_adapter.shutil, "which", lambda cmd: "wt.exe" if cmd == "wt" else None)
    launched: list[list[str]] = []
    monkeypatch.setattr(shell_adapter.subprocess, "Popen", lambda argv: launched.append(argv))

    args = rc.build_parser().parse_args(["ios", "3742"])
    assert rc.cmd_ios(args, cfg) == 0
    assert len(launched) == 1
    assert "--title" in launched[0]
    assert "ios:customer-expo" in launched[0]


def test_classify_pr_checks():
    assert rc.classify_pr_checks([])[0] == "PASS"
    assert rc.classify_pr_checks([{"name": "ci", "status": "COMPLETED", "conclusion": "SUCCESS"}])[0] == "PASS"
    assert rc.classify_pr_checks([{"name": "ci", "status": "IN_PROGRESS", "conclusion": ""}])[0] == "PENDING"
    assert rc.classify_pr_checks([{"name": "ci", "status": "COMPLETED", "conclusion": "FAILURE"}])[0] == "FAIL"


def test_extract_and_format_ship_note(tmp_path):
    report = tmp_path / "reports" / "3742.md"
    report.parent.mkdir(parents=True)
    report.write_text("# Report\n\n## Odoo note\nShipped category tiles & tests.\n\n## Next\nDone\n", encoding="utf-8")

    note = rc.extract_ship_note("3742", "RECKN-3742-category-tiles", ["https://github.com/org/repo/pull/1"], batch_dir=tmp_path)
    assert note == "Shipped category tiles & tests."
    assert rc.format_odoo_note_html(note) == "<p>Shipped category tiles &amp; tests.</p>"

    explicit = rc.extract_ship_note("3742", "RECKN-3742-category-tiles", [], batch_dir=tmp_path, explicit_note="Custom note")
    assert explicit == "Custom note"


def test_build_fix_command_headless_and_interactive(tmp_path):
    primary = tmp_path / "reckn-backend"
    extra = tmp_path / "customer-expo"
    dec = tmp_path / "decisions" / "3742.md"

    argv, env = rc.build_fix_command(
        "agy", {"cmd": "agy"}, primary, [extra], dec, "RECKN-3742-category-tiles", "Fix button alignment", interactive=False
    )
    assert argv[:2] == ["agy", "--dangerously-skip-permissions"]
    assert "--add-dir" in argv
    assert argv[-2] == "-p"
    assert "Fix button alignment" in argv[-1]
    assert env == {}

    argv_int, env_pro = rc.build_fix_command(
        "claude-pro",
        {"cmd": "claude", "env": {"CLAUDE_CONFIG_DIR": "~/.claude-personal"}},
        primary,
        [],
        dec,
        "RECKN-3742-category-tiles",
        None,
        interactive=True,
    )
    assert argv_int[0] == "claude"
    assert "-p" not in argv_int
    assert env_pro["CLAUDE_CONFIG_DIR"].endswith(".claude-personal")

    argv_multi, _ = rc.build_runtime_command(
        "claude-max", {"cmd": "claude"}, tmp_path / "p.md", primary, [extra], interactive=True
    )
    assert argv_multi[:4] == ["claude", "--add-dir", str(extra), "--"]

    argv_sonnet, _ = rc.build_runtime_command(
        "claude-max",
        {"cmd": "claude"},
        tmp_path / "p.md",
        primary,
        [extra],
        interactive=False,
        model="sonnet",
        effort="medium",
    )
    assert argv_sonnet[:10] == [
        "claude",
        "-p",
        "--permission-mode",
        "auto",
        "--model",
        "sonnet",
        "--effort",
        "medium",
        "--add-dir",
        str(extra),
    ]
    assert argv_sonnet[10] == "--"


def test_collect_worktree_status_lists_active_worktrees(tmp_path):
    wt = tmp_path / ".worktrees" / "RECKN-3745-booking-chats" / "reckn-backend"
    wt.mkdir(parents=True)
    subprocess.run(["git", "-C", str(wt), "init"], check=True, capture_output=True)
    (wt / "dirty.txt").write_text("wip\n", encoding="utf-8")

    cfg = {
        "worktrees_root": str(tmp_path / ".worktrees"),
        "projects": {"reckn": {"repos": [{"name": "reckn-backend", "integration_branch": "dev"}]}},
    }
    rows = rc.collect_worktree_status(cfg, include_pr=False)
    assert len(rows) == 1
    assert rows[0]["branch"] == "RECKN-3745-booking-chats"
    assert rows[0]["repo"] == "reckn-backend"
    assert rows[0]["dirty"] == 1
    assert rows[0]["pr"] == "-"


def test_cmd_ship_blocks_when_no_prs_exist(monkeypatch, tmp_path):
    repo_dir = tmp_path / "reckn-backend"
    repo_dir.mkdir()
    cfg = {
        "worktrees_root": str(tmp_path / ".worktrees"),
        "projects": {
            "reckn": {
                "odoo_project_id": 2,
                "odoo_project_name": "Reck'N",
                "branch_prefix": "RECKN",
                "repos": [{"name": "reckn-backend", "path": str(repo_dir), "integration_branch": "dev", "pr_target": "dev"}],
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
            tmp_path / "03-3745-builder.md",
            None,
            "RECKN-3745-booking-chats",
            cfg["projects"]["reckn"]["repos"],
        ),
    )
    monkeypatch.setattr(
        github_adapter,
        "run",
        lambda *_a, **_kw: subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="no pull requests found"),
    )
    args = rc.build_parser().parse_args(["ship", "3745", "--yes"])
    assert rc.cmd_ship(args, cfg) == 1


def test_extract_e2e_scenario_and_prompt(tmp_path):
    dec = tmp_path / "3745.md"
    dec.write_text(
        "# RECKN-3745 decision\n\n## Decisions\n- Foo\n\n## E2E scenario\n1. Open Entertainer tab\n2. Send booking chat message\n\n## Open\n- None\n",
        encoding="utf-8",
    )
    scenario = rc.extract_e2e_scenario(dec)
    assert scenario == "1. Open Entertainer tab\n2. Send booking chat message"

    prompt = rc.build_e2e_prompt(
        "3745",
        "RECKN-3745-booking-chats",
        "customer-expo",
        "appxcaleair@192.168.40.13",
        "iPhone 16 Pro",
        scenario,
        tmp_path / "ev",
        notes_path=tmp_path / "3745-notes.md",
    )
    assert "agent-device" in prompt
    assert "iPhone 16 Pro" in prompt
    assert "Send booking chat message" in prompt
    assert "3745-notes.md" in prompt


def test_parse_e2e_verdict_variants():
    assert rc.parse_e2e_verdict("E2E VERDICT: PASS\nFAILED STEP: none\n") == ("PASS", "")
    assert rc.parse_e2e_verdict("E2E VERDICT: FAIL_PRODUCT\nFAILED STEP: step 5\n") == ("FAIL_PRODUCT", "step 5")
    assert rc.parse_e2e_verdict("E2E VERDICT: FAIL_ENV\nFAILED STEP: metro\n") == ("FAIL_ENV", "metro")
    assert rc.parse_e2e_verdict("E2E VERDICT: BLOCKED\nFAILED STEP: step 1\n") == ("BLOCKED", "step 1")
    assert rc.parse_e2e_verdict("E2E VERDICT: FAIL (blocked, not a product failure)\n") == ("BLOCKED", "")
    assert rc.parse_e2e_verdict("no verdict here") == ("UNKNOWN", "")


def test_decide_heal_action_convergence_guards():
    assert rc.decide_heal_action("PASS", "", None, 0, 2)[0] == "done"
    assert rc.decide_heal_action("BLOCKED", "step 1", None, 0, 2)[0] == "stop"
    assert rc.decide_heal_action("UNKNOWN", "", None, 0, 2)[0] == "stop"
    assert rc.decide_heal_action("FAIL_ENV", "metro", None, 0, 2)[0] == "heal_env"
    assert rc.decide_heal_action("FAIL_PRODUCT", "step 3", None, 0, 2)[0] == "heal_product"
    # Same step failing twice triggers stagnation stop.
    assert rc.decide_heal_action("FAIL_PRODUCT", "step 3", "step 3", 1, 2)[0] == "stop"
    # Budget exhausted triggers stop.
    assert rc.decide_heal_action("FAIL_PRODUCT", "step 4", "step 3", 2, 2)[0] == "stop"


def test_dev_port_override_and_notify_url_resolution(tmp_path, monkeypatch):
    cfg = {
        "worktrees_root": str(tmp_path / ".worktrees"),
        "projects": {"reckn": {"repos": [{"name": "reckn-backend", "path": str(tmp_path / "reckn-backend")}]}},
    }
    _, tabs = rc.build_dev_launch_plan(cfg, "reckn", only_arg="api", port=8001)
    assert "runserver 0.0.0.0:8001" in tabs[0][2]

    monkeypatch.delenv("RUN_CARD_NOTIFY_URL", raising=False)
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "notify.local.md").write_text("# Notify\nhttps://ntfy.sh/test-topic\n", encoding="utf-8")
    assert rc.resolve_notify_url(tmp_path) == "https://ntfy.sh/test-topic"

    # Simulator lock acquires and cleans up cleanly.
    with rc.simulator_lock("iPhone 16 Pro", lock_dir=tmp_path) as lf:
        assert lf.exists()
    assert not lf.exists()


def test_e2e_mounts_card_and_backend_repos_and_disposable_fixture_policy(tmp_path, capsys, monkeypatch):
    backend_main = tmp_path / "reckn-backend"
    mobile_main = tmp_path / "customer-expo"
    backend_main.mkdir()
    mobile_main.mkdir()

    branch = "RECKN-3744-nav-home-wallet"
    wt_root = tmp_path / ".worktrees"
    mobile_wt = wt_root / branch / "customer-expo"
    mobile_wt.mkdir(parents=True)

    project_cfg = {
        "repos": [
            {"name": "reckn-backend", "path": str(backend_main), "kind": "backend"},
            {"name": "customer-expo", "path": str(mobile_main), "kind": "mobile"},
        ]
    }
    cfg = {
        "worktrees_root": str(wt_root),
        "mac_builder": {
            "user": "appxcaleair",
            "host": "192.168.40.13",
            "repos": {"customer-expo": "~/camilo/customer-expo"},
        },
        "runtimes": {
            "claude-max": {"cmd": "claude"},
            "agy": {"cmd": "agy"},
        },
        "projects": {"reckn": project_cfg},
    }

    # Card only targets mobile, yet backend main checkout is auto-included; mobile uses its worktree.
    repo_dirs = rc._resolve_e2e_repo_dirs(cfg, project_cfg, branch, [project_cfg["repos"][1]])
    assert repo_dirs == [("customer-expo", mobile_wt), ("reckn-backend", backend_main)]

    prompt = rc.build_e2e_prompt(
        "3744",
        branch,
        "customer-expo",
        "appxcaleair@192.168.40.13",
        "iPhone 16 Pro",
        "1. Verify settlement",
        tmp_path / "ev",
        notes_path=tmp_path / "3744-notes.md",
        repo_dirs=repo_dirs,
    )
    assert "## Local Card Repos (already added via --add-dir)" in prompt
    assert str(backend_main) in prompt
    assert str(mobile_wt) in prompt
    assert "qa-e2e-3744-*@yopmail.com" in prompt
    assert "never emit bare `FAIL`" in prompt

    # Dry-run checks --add-dir and `--` separator for claude, and --add-dir before -p for agy.
    batch_dir = tmp_path / "batch"
    (batch_dir / "decisions").mkdir(parents=True)
    (batch_dir / "decisions" / "3744.md").write_text("## E2E scenario\n1. Check wallet\n", encoding="utf-8")

    monkeypatch.setattr(
        e2e_cmd,
        "resolve_card_branch_and_repos",
        lambda *_a, **_kw: (
            "reckn",
            project_cfg,
            batch_dir,
            None,
            None,
            branch,
            [project_cfg["repos"][1]],
        ),
    )
    for rt, expect_sep in (("claude-max", True), ("agy", False)):
        args = argparse.Namespace(
            card_id="3744",
            project="reckn",
            repo=None,
            host=None,
            device="iPhone 16 Pro",
            scenario=None,
            runtime=rt,
            model=None,
            effort=None,
            interactive=False,
            skip_build=True,
            dry_run=True,
        )
        assert rc._cmd_e2e_once(args, cfg) == 0
        out = capsys.readouterr().out
        assert "--add-dir" in out
        assert "reckn-backend" in out
        if expect_sep:
            assert " -- <e2e_prompt>" in out
        else:
            assert " -p <e2e_prompt>" in out


def test_e2e_writes_prompt_file_for_large_scenarios_and_embeds_screenshots(tmp_path):
    from runcard.adapters.runtime import build_e2e_command
    from runcard.core.formatting import format_e2e_report

    prompt_file = tmp_path / "reports" / "3819-e2e-prompt.md"
    huge_scenario = "1. Verify payout handshake\n" + ("x" * 40_000)
    prompt = rc.build_e2e_prompt(
        "3819",
        "RECKN-3819-payout-handshake",
        "reckn-host-app",
        "appxcaleair@192.168.40.13",
        "iPhone 16 Pro",
        huge_scenario,
        tmp_path / "reports" / "3819-e2e",
        notes_path=tmp_path / "reports" / "3819-notes.md",
    )
    assert "MANDATORY screenshots for every executed step" in prompt
    assert "Do NOT emit `E2E VERDICT: PASS` with 0 screenshots" in prompt

    # Command argv only passes the short prompt-file pointer (never exceeds Windows CreateProcess 32KB limit).
    argv, _ = build_e2e_command("agy", {"cmd": "agy"}, prompt_file, [], interactive=False)
    assert sum(len(a) for a in argv) < 500
    assert str(prompt_file) in argv[-1]

    ev_dir = tmp_path / "reports" / "3819-e2e"
    report_with_shots = format_e2e_report(
        "3819",
        "reckn-host-app",
        "iPhone 16 Pro",
        "agy",
        ev_dir,
        "E2E VERDICT: PASS",
        screenshots=["01-login.png", "02-payout.png"],
    )
    assert "## Screenshots (2)" in report_with_shots
    assert "![01-login.png](3819-e2e/01-login.png)" in report_with_shots
    assert "![02-payout.png](3819-e2e/02-payout.png)" in report_with_shots

    report_empty = format_e2e_report("3819", "reckn-host-app", "iPhone 16 Pro", "agy", ev_dir, "out", screenshots=[])
    assert "## Screenshots (0)" in report_empty
    assert "0 screenshots" in report_empty


def test_parse_e2e_review_and_report_follow_ups_section(tmp_path):
    from runcard.core.formatting import format_e2e_report
    from runcard.core.verdict import parse_e2e_review

    output = (
        "Step 1 PASS\n"
        "E2E VERDICT: PASS\n"
        "FAILED STEP: none\n"
        "FOLLOW-UPS: Card tap in My applications should open gig detail; Align COP suffix spacing\n"
        "LEFTOVERS: QA event 3819-live on venue 110\n"
    )
    review = parse_e2e_review(output)
    assert review["follow_ups"] == [
        "Card tap in My applications should open gig detail",
        "Align COP suffix spacing",
    ]
    assert review["leftovers"] == ["QA event 3819-live on venue 110"]
    assert parse_e2e_review("FOLLOW-UPS: none\nLEFTOVERS: n/a\n") == {"follow_ups": [], "leftovers": []}

    report = format_e2e_report(
        "3819",
        "reckn-host-app",
        "iPhone 16 Pro",
        "agy",
        tmp_path / "3819-e2e",
        output,
        screenshots=["01-step.png"],
        follow_ups=review["follow_ups"],
        leftovers=review["leftovers"],
    )
    assert "## Post-E2E Review" in report
    assert "- [ ] Card tap in My applications should open gig detail" in report
    assert "- QA event 3819-live on venue 110" in report
