"""Tests for declarative demo-E2E suites, prompt generation, video embedding, and CLI flows."""
from __future__ import annotations

import subprocess
from contextlib import nullcontext
from pathlib import Path

import pytest

from runcard.cli import build_parser
from runcard.commands.demo_e2e import cmd_demo_e2e
from runcard.commands.demo_pack import discover_demo_videos
from runcard.constants import CardError, SUITES_DIR
from runcard.core.config import load_config
from runcard.core.demo_pack import DemoCard
from runcard.core.demo_render import render_demo_pack_html, render_demo_pack_md
from runcard.core.suites import (
    build_track_e2e_prompt,
    format_tracks_table,
    load_suites,
    select_tracks,
)


def test_real_reckn_suites_load_and_validate():
    suites_dir = SUITES_DIR / "reckn"
    tracks = load_suites(suites_dir)
    assert len(tracks) == 14
    assert {t.suite for t in tracks} == {"pos", "events", "modes", "host", "i18n"}

    ids = [t.id for t in tracks]
    assert len(ids) == len(set(ids))

    valid_apps = {"customer-expo", "reckn-host-app"}
    for t in tracks:
        assert t.title and t.roles and t.currency and t.lang
        assert t.steps, f"Track {t.id} must have steps"
        assert t.apps and set(t.apps) <= valid_apps

    assert [t.id for t in tracks if t.opt_in] == ["modes-brand-smoke"]
    for path in sorted(suites_dir.glob("*.yaml")):
        assert "password:" not in path.read_text(encoding="utf-8").lower()


def test_load_suites_rejects_malformed_yaml_and_unsafe_track_ids(tmp_path: Path):
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "broken.yaml").write_text("suite: broken\ntracks: [\n", encoding="utf-8")
    with pytest.raises(CardError, match="Malformed YAML"):
        load_suites(broken)

    for bad_id in ("../evil", "bad id", "a/b", "track;rm"):
        case_dir = tmp_path / f"case-{abs(hash(bad_id))}"
        case_dir.mkdir()
        (case_dir / "bad.yaml").write_text(
            f"suite: bad\ntracks:\n"
            f"  - id: '{bad_id}'\n    title: Bad\n    apps: [customer-expo]\n"
            f"    roles: qa\n    currency: USD\n    lang: EN\n    steps: ['step 1']\n",
            encoding="utf-8",
        )
        with pytest.raises(CardError, match="invalid track id"):
            load_suites(case_dir)


def test_select_tracks_filtering_opt_in_and_errors():
    tracks = load_suites(SUITES_DIR / "reckn")
    assert len(select_tracks(tracks)) == 13
    assert len(select_tracks(tracks, include_opt_in=True)) == 14

    pos_only = select_tracks(tracks, suites="pos")
    assert [t.id for t in pos_only] == [
        "pos-usd-order-voucher",
        "pos-cop-order-wompi",
        "pos-open-tab-lifecycle",
        "pos-wallet-coupons-vouchers",
    ]
    assert len(select_tracks(tracks, suites="modes")) == 3
    assert len(select_tracks(tracks, suites="modes", include_opt_in=True)) == 4
    assert [t.id for t in select_tracks(tracks, track_ids="modes-brand-smoke,i18n-en-es-customer-host")] == [
        "i18n-en-es-customer-host",
        "modes-brand-smoke",
    ]
    with pytest.raises(CardError, match="Unknown suite"):
        select_tracks(tracks, suites="nonexistent")
    with pytest.raises(CardError, match="Unknown track"):
        select_tracks(tracks, track_ids="no-such-track")


def test_build_track_e2e_prompt_contains_verified_record_protocol_and_multi_app_guard(tmp_path: Path):
    tracks = load_suites(SUITES_DIR / "reckn")
    track = select_tracks(tracks, track_ids="pos-open-tab-lifecycle")[0]
    ev_dir = tmp_path / "demo-2026-12-10-videos" / track.id
    missing_qa = tmp_path / "missing-qa-accounts.local.md"

    prompt_no_qa = build_track_e2e_prompt(
        track, "dev", "appxcaleair@192.168.40.13", "iPhone 16 Pro",
        ev_dir, f"{track.id}.mp4", qa_accounts_path=missing_qa,
        repo_dirs=[("reckn-backend", tmp_path / "reckn-backend")],
        metro_ports={"customer-expo": 8081, "reckn-host-app": 8082},
    )
    assert str(missing_qa) not in prompt_no_qa
    assert f"rm -rf /tmp/demo-e2e-{track.id} && mkdir -p /tmp/demo-e2e-{track.id}" in prompt_no_qa
    assert f"agent-device record start /tmp/demo-e2e-{track.id}/{track.id}.mp4 --scope device --fps 15" in prompt_no_qa
    assert "NEVER call `agent-device close` before `agent-device record stop`" in prompt_no_qa
    assert "agent-device open <second-app> --foreground" in prompt_no_qa
    assert f"scp -o BatchMode=yes 'appxcaleair@192.168.40.13:/tmp/demo-e2e-{track.id}/*.mp4'" in prompt_no_qa
    assert "Do NOT emit E2E VERDICT: PASS with 0 .mp4 video files" in prompt_no_qa
    step5 = prompt_no_qa.split("5. ALWAYS call")[1]
    assert step5.index("agent-device record stop") < step5.index("agent-device close")
    assert "FOLLOW-UPS:" in prompt_no_qa and "LEFTOVERS:" in prompt_no_qa

    existing_qa = tmp_path / "qa-accounts.local.md"
    existing_qa.write_text("# accounts\n", encoding="utf-8")
    prompt_with_qa = build_track_e2e_prompt(
        track, "dev", "appxcaleair@192.168.40.13", "iPhone 16 Pro",
        ev_dir, f"{track.id}.mp4", qa_accounts_path=existing_qa,
    )
    assert str(existing_qa) in prompt_with_qa


def test_discover_demo_videos_date_window_and_html_embedding(tmp_path: Path):
    # Outside window (too old)
    old_dir = tmp_path / "demo-2026-12-01-videos" / "pos-usd-order-voucher"
    old_dir.mkdir(parents=True)
    (old_dir / "pos-usd-order-voucher.mp4").write_bytes(b"old")

    # Thursday recordings
    thu_pos = tmp_path / "demo-2026-12-10-videos" / "pos-usd-order-voucher"
    thu_pos.mkdir(parents=True)
    (thu_pos / "pos-usd-order-voucher.mp4").write_bytes(b"thu-pos")
    (thu_pos / "verdict.txt").write_text("FAIL_PRODUCT", encoding="utf-8")

    thu_i18n = tmp_path / "demo-2026-12-10-videos" / "i18n-en-es-customer-host"
    thu_i18n.mkdir(parents=True)
    thu_i18n_mp4 = thu_i18n / "i18n-en-es-customer-host.mp4"
    thu_i18n_mp4.write_bytes(b"thu-i18n")
    (thu_i18n / "verdict.txt").write_text("PASS", encoding="utf-8")

    # Friday re-run of pos-usd-order-voucher should supersede Thursday's
    fri_pos = tmp_path / "demo-2026-12-11-videos" / "pos-usd-order-voucher"
    fri_pos.mkdir(parents=True)
    fri_pos_mp4 = fri_pos / "pos-usd-order-voucher.mp4"
    fri_pos_mp4.write_bytes(b"fri-pos")
    (fri_pos / "verdict.txt").write_text("PASS", encoding="utf-8")

    discovered = discover_demo_videos(tmp_path, since_date="2026-12-04", today="2026-12-11")
    assert discovered == [
        ("i18n-en-es-customer-host", thu_i18n_mp4, "PASS"),
        ("pos-usd-order-voucher", fri_pos_mp4, "PASS"),
    ]

    cards = [DemoCard(card_id="3820", title="Standing Ovation", repos=["customer-expo"], role="Entertainer")]
    md = render_demo_pack_md("Reck'N", "2026-12-04", "2026-12-11", cards, demo_videos=discovered)
    assert "## Demo E2E Videos" in md and "pos-usd-order-voucher.mp4" in md

    html_doc = render_demo_pack_html("Reck'N", "2026-12-04", "2026-12-11", cards, demo_videos=discovered)
    assert "Demo E2E Videos (2)" in html_doc
    assert '<video controls preload="metadata" src="file:///' in html_doc
    assert "pos-usd-order-voucher" in html_doc and "i18n-en-es-customer-host" in html_doc


def test_cmd_demo_e2e_list_dry_run_and_metro_restart(monkeypatch, capsys, tmp_path: Path):
    def _forbid(*args, **kwargs):
        raise AssertionError(f"Unexpected external call: {args} {kwargs}")

    monkeypatch.setattr("runcard.commands.demo_e2e.ssh_run", _forbid)
    monkeypatch.setattr("runcard.commands.demo_e2e.stream", _forbid)
    monkeypatch.setattr("runcard.commands.demo_e2e.detect_local_lan_ip", _forbid)
    monkeypatch.setattr("runcard.commands.demo_e2e.simulator_lock", _forbid)
    monkeypatch.setattr("runcard.commands.demo_e2e.cmd_demo_pack", _forbid)

    cfg = load_config()
    parser = build_parser()

    assert cmd_demo_e2e(parser.parse_args(["demo-e2e", "--list"]), cfg) == 0
    list_out = capsys.readouterr().out
    assert "pos-usd-order-voucher" in list_out and "14 track(s) across 5 suite(s)" in list_out

    assert cmd_demo_e2e(parser.parse_args(["demo-e2e", "--suite", "pos", "--dry-run", "--skip-build"]), cfg) == 0
    dry_out = capsys.readouterr().out
    assert "tracks=4" in dry_out and "[dry-run] prep" not in dry_out

    with pytest.raises(CardError, match="--list"):
        cmd_demo_e2e(parser.parse_args(["demo-e2e"]), cfg)

    # Verify non-skip-build kills stale Metro before starting it, and aborts on Metro error.
    events: list[str] = []
    monkeypatch.setattr("runcard.commands.demo_e2e.REPO_ROOT", tmp_path)
    monkeypatch.setattr("runcard.commands.demo_e2e.simulator_lock", lambda _dev: nullcontext())
    monkeypatch.setattr("runcard.commands.demo_e2e.detect_local_lan_ip", lambda _t: "192.168.40.10")
    monkeypatch.setattr("runcard.commands.demo_e2e.kill_remote_metro", lambda _t, port=None: events.append(f"kill:{port}"))

    def _fake_ssh(_target, cmd, capture=True):
        if "expo run:ios" in cmd:
            events.append("build")
            return subprocess.CompletedProcess(["ssh"], 0, "", "")
        events.append("metro")
        return subprocess.CompletedProcess(["ssh"], 1, "", "port busy")

    monkeypatch.setattr("runcard.commands.demo_e2e.ssh_run", _fake_ssh)
    rc = cmd_demo_e2e(parser.parse_args(["demo-e2e", "--track", "pos-usd-order-voucher"]), cfg)
    assert rc == 1
    assert events == ["build", "kill:8081", "metro"]
    assert "Metro start failed" in capsys.readouterr().err

    # Verify stale .mp4/.png cleanup before re-running and 0-video stderr warning.
    from datetime import date as _date

    ev_dir = tmp_path / "state" / "reckn" / f"demo-{_date.today().isoformat()}-videos" / "pos-usd-order-voucher"
    ev_dir.mkdir(parents=True)
    stale_mp4 = ev_dir / "stale.mp4"
    stale_png = ev_dir / "01-stale.png"
    stale_mp4.write_bytes(b"old-video")
    stale_png.write_bytes(b"old-shot")
    monkeypatch.setattr("runcard.commands.demo_e2e.ssh_run", lambda *_a, **_kw: subprocess.CompletedProcess(["ssh"], 0, "", ""))
    monkeypatch.setattr("runcard.commands.demo_e2e.stream", lambda *_a, **_kw: (0, "E2E VERDICT: PASS\nFAILED STEP: none\n"))
    monkeypatch.setattr("runcard.commands.demo_e2e.cmd_demo_pack", lambda *_a, **_kw: 0)
    rc2 = cmd_demo_e2e(parser.parse_args(["demo-e2e", "--track", "pos-usd-order-voucher", "--skip-build"]), cfg)
    assert rc2 == 0
    assert not stale_mp4.exists() and not stale_png.exists()
    assert "WARNING: 0 videos found for pos-usd-order-voucher" in capsys.readouterr().err

    assert "Total: 14 track(s)" in format_tracks_table(load_suites(SUITES_DIR / "reckn"))
