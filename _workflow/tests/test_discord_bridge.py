import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import discord_bridge as db
import run_card as rc


def test_authorization_allowlist():
    cfg = {"bot_token": "x", "allowed_user_id": 111, "channels": {"reckn": 222, "nomina": 333}}
    assert db.is_authorized(cfg, 111, 222) == "reckn"
    assert db.is_authorized(cfg, 111, 333) == "nomina"
    assert db.is_authorized(cfg, 999, 222) is None  # wrong user
    assert db.is_authorized(cfg, 111, 444) is None  # wrong channel


def test_parse_command_and_argv_mapping():
    assert db.parse_command("hello") is None
    assert db.parse_command("!status") == ("status", [])
    assert db.parse_command("!fix 3747 Fix tile alignment on iPhone 11") == (
        "fix",
        ["3747", "Fix tile alignment on iPhone 11"],
    )

    argv_fix = db.build_run_card_argv("fix", ["3747", "Fix tile alignment"], "reckn")
    assert argv_fix[-5:] == ["fix", "3747", "Fix tile alignment", "--project", "reckn"]

    argv_e2e = db.build_run_card_argv("e2e", ["3747", "skip"], "reckn")
    assert "--max-heal" in argv_e2e and "--skip-build" in argv_e2e

    assert db.build_run_card_argv("pr", ["not-a-number"], "reckn") is None


def test_two_step_ship_confirmation_ttl():
    pending = {222: db.PendingShip(card_id="3747", project="reckn", created_at=1000.0)}
    # Wrong card does not consume.
    assert db.verify_pending_ship(pending, 222, "9999", now=1050.0) is None
    assert 222 in pending
    # Expired does not pass.
    assert db.verify_pending_ship(pending, 222, "3747", now=1400.0) is None
    assert 222 not in pending
    # Valid within TTL succeeds and consumes once.
    pending[222] = db.PendingShip(card_id="3747", project="reckn", created_at=1000.0)
    ok = db.verify_pending_ship(pending, 222, "3747", now=1100.0)
    assert ok is not None and ok.card_id == "3747"
    assert 222 not in pending


def test_per_project_notify_url_and_bot_config_loading(tmp_path, monkeypatch):
    monkeypatch.delenv("RUN_CARD_NOTIFY_URL", raising=False)
    (tmp_path / "state" / "reckn").mkdir(parents=True)
    (tmp_path / "state" / "reckn" / "notify.local.md").write_text("https://discord.com/api/webhooks/1/a\n", encoding="utf-8")
    assert rc.resolve_notify_url(tmp_path, project="reckn") == "https://discord.com/api/webhooks/1/a"

    bot_cfg = {"bot_token": "tok", "allowed_user_id": 1, "channels": {"reckn": 10}}
    (tmp_path / "state" / "discord.local.json").write_text(json.dumps(bot_cfg), encoding="utf-8")
    loaded = rc.load_discord_bot_config(tmp_path)
    assert loaded["channels"]["reckn"] == 10


def test_herdr_target_resolution_prefers_working_pane():
    agents = [
        {"pane_id": "w1:p1", "agent": "claude", "agent_status": "idle", "terminal_title_stripped": "old 3744 planner", "cwd": "C:/a"},
        {"pane_id": "wP:pD", "agent": "claude", "agent_status": "working", "terminal_title_stripped": "08-3744-nav-home-wallet-builder", "cwd": "C:/b"},
    ]
    assert db.resolve_herdr_target(agents, "3744")["pane_id"] == "wP:pD"
    assert db.resolve_herdr_target(agents, "w1:p1")["pane_id"] == "w1:p1"
    assert db.parse_command("!say 3744 /exit") == ("say", ["3744", "/exit"])
