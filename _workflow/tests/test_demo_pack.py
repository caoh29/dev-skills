"""Unit tests for weekly `run-card demo-pack` core parsing, grouping, and rendering."""
from __future__ import annotations

from pathlib import Path

from runcard.core.demo_pack import (
    DemoCard,
    classify_demo_role,
    extract_demo_steps_and_caveats,
    extract_title,
    group_cards_by_role,
    parse_merge_line,
    pick_key_screenshots,
)
from runcard.core.demo_render import render_demo_pack_html, render_demo_pack_md


def test_parse_merge_line_extracts_card_pr_and_author():
    line = "abc123|2026-12-10|cronox20@hotmail.com|Merge pull request #766 from appxcale-reckn-org/RECKN-3820-standing-ovation"
    assert parse_merge_line(line) == (
        "3820",
        "#766",
        "2026-12-10",
        "cronox20@hotmail.com",
        "Merge pull request #766 from appxcale-reckn-org/RECKN-3820-standing-ovation",
    )
    # Non-PR back-merges are ignored.
    back_merge = "def456|2026-12-09|cronox20@hotmail.com|Merge remote-tracking branch 'origin/dev' into RECKN-3859-venue-requests"
    assert parse_merge_line(back_merge)[1] is None


def test_classify_demo_role_groups_by_user_persona():
    assert classify_demo_role("Standing ovation for entertainers", ["customer-expo", "reckn-backend"]) == "Entertainer"
    assert classify_demo_role("External partners payouts", ["dashboard", "reckn-backend"]) == "Dashboard / Payouts"
    assert classify_demo_role("Host invite statuses", ["reckn-host-app"]) == "Host / Venue"
    assert classify_demo_role("Organizer venue request", ["customer-expo", "reckn-backend"]) == "Organizer"
    assert classify_demo_role("Email signup gender", ["customer-expo"]) == "Customer / General"


def test_extract_title_steps_caveats_and_even_screenshot_sampling(tmp_path):
    decision = "# RECKN-3820 — Standing Ovation\n\n## E2E scenario\n1. Open event screen\n2. Tap standing ovation\n3. Verify badge\n"
    notes = "## E2E\n- Step 2 PASS\n- Leftover QA data: test event 3820\n- Step 4 NOT COVERED live\n"
    assert extract_title("3820", decision, []) == "Standing Ovation"
    steps, caveats = extract_demo_steps_and_caveats("1. Open event\n2. Tap ovation", decision, notes)
    assert steps == ["Open event", "Tap ovation"]
    assert len(caveats) == 2

    shots = [tmp_path / f"{i:02d}-step.png" for i in range(1, 11)]
    picked = pick_key_screenshots(shots, max_shots=4)
    assert [p.name for p in picked] == ["01-step.png", "04-step.png", "07-step.png", "10-step.png"]


def test_render_demo_pack_md_and_html_group_and_flag_missing_e2e(tmp_path):
    shot = tmp_path / "01-home.png"
    shot.write_bytes(b"png")
    cards = [
        DemoCard(
            card_id="3820",
            title="Standing Ovation",
            repos=["customer-expo", "reckn-backend"],
            prs=["customer-expo#348", "reckn-backend#766"],
            last_merged_date="2026-12-10",
            role="Entertainer",
            demo_steps=["Open event", "Tap ovation"],
            caveats=["Leftover QA data"],
            screenshots=[shot],
            total_screenshots=12,
        ),
        DemoCard(
            card_id="3865",
            title="Email signup gender",
            repos=["customer-expo"],
            prs=["customer-expo#343"],
            last_merged_date="2026-12-07",
            role="Customer / General",
            demo_steps=[],
            caveats=[],
            screenshots=[],
            total_screenshots=0,
        ),
    ]
    grouped = group_cards_by_role(cards)
    assert [r for r, _ in grouped] == ["Entertainer", "Customer / General"]

    md = render_demo_pack_md("Reck'N", "2026-12-04", "2026-12-10", cards)
    assert "**Manual dry-run needed (0 E2E screenshots):** `3865`" in md
    assert "### Entertainer (1)" in md
    assert "3820 — Standing Ovation" in md
    assert "01-home.png" in md

    html_doc = render_demo_pack_html("Reck'N", "2026-12-04", "2026-12-10", cards)
    assert "Reck&#x27;N Weekly Demo Pack" in html_doc
    assert "0 E2E shots" in html_doc
    assert 'data-card="3820"' in html_doc
    assert "01-home.png" in html_doc
