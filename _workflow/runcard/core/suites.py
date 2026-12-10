"""Pure declarative demo-E2E suite loader, selector, formatter, and prompt builder."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from runcard.constants import CardError, MAC_ENV_PREFIX, TRACK_ID_RE


@dataclass
class DemoTrack:
    id: str
    suite: str
    title: str
    apps: list[str]
    roles: str
    currency: str
    lang: str
    steps: list[str]
    caveats: list[str] = field(default_factory=list)
    opt_in: bool = False


def _req_str(raw: dict[str, Any], key: str, ctx: str) -> str:
    val = raw.get(key)
    if not isinstance(val, str) or not val.strip():
        raise CardError(f"{ctx}: missing or invalid string field '{key}'")
    return val.strip()


def _str_list(raw: dict[str, Any], key: str, ctx: str, *, required: bool) -> list[str]:
    val = raw.get(key)
    if val is None:
        if required:
            raise CardError(f"{ctx}: missing required list field '{key}'")
        return []
    if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
        raise CardError(f"{ctx}: field '{key}' must be a list of non-empty strings")
    items = [x.strip() for x in val]
    if required and not items:
        raise CardError(f"{ctx}: field '{key}' must not be empty")
    return items


def load_suites(suites_dir: Path) -> list[DemoTrack]:
    """Load and validate all `*.yaml` demo suite files in sorted order."""
    if not suites_dir.is_dir():
        raise CardError(f"Suites directory not found: {suites_dir}")
    files = sorted(suites_dir.glob("*.yaml"))
    if not files:
        raise CardError(f"No suite YAML files found in {suites_dir}")

    tracks: list[DemoTrack] = []
    seen_ids: set[str] = set()
    for path in files:
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise CardError(f"Malformed YAML in {path.name}: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("tracks"), list) or not data["tracks"]:
            raise CardError(f"{path.name}: expected mapping with non-empty 'tracks' list")
        suite_name = str(data.get("suite") or path.stem).strip()
        for idx, item in enumerate(data["tracks"], start=1):
            ctx = f"{path.name} track #{idx}"
            if not isinstance(item, dict):
                raise CardError(f"{ctx}: expected mapping")
            tid = _req_str(item, "id", ctx)
            if not TRACK_ID_RE.fullmatch(tid):
                raise CardError(f"{ctx}: invalid track id '{tid}' (must match {TRACK_ID_RE.pattern})")
            if tid in seen_ids:
                raise CardError(f"Duplicate track id '{tid}' in {path.name}")
            seen_ids.add(tid)
            opt_in = item.get("opt_in", False)
            if not isinstance(opt_in, bool):
                raise CardError(f"{ctx}: 'opt_in' must be a boolean")
            tracks.append(DemoTrack(
                id=tid, suite=str(item.get("suite") or suite_name).strip(),
                title=_req_str(item, "title", ctx), apps=_str_list(item, "apps", ctx, required=True),
                roles=_req_str(item, "roles", ctx), currency=_req_str(item, "currency", ctx),
                lang=_req_str(item, "lang", ctx), steps=_str_list(item, "steps", ctx, required=True),
                caveats=_str_list(item, "caveats", ctx, required=False), opt_in=opt_in,
            ))
    return tracks


def _csv_items(value: str | list[str] | None) -> list[str]:
    if not value:
        return []
    chunks = [value] if isinstance(value, str) else list(value)
    return list(dict.fromkeys(p.strip() for c in chunks for p in str(c).split(",") if p.strip()))


def select_tracks(
    tracks: list[DemoTrack], *, suites: str | list[str] | None = None,
    track_ids: str | list[str] | None = None, include_opt_in: bool = False,
) -> list[DemoTrack]:
    """Filter tracks by suite name(s), track ID(s), or all non-opt-in tracks."""
    wanted_suites = _csv_items(suites)
    wanted_ids = _csv_items(track_ids)

    known_suites = sorted({t.suite for t in tracks})
    if bad_suites := [s for s in wanted_suites if s not in known_suites]:
        raise CardError(f"Unknown suite(s): {', '.join(bad_suites)}. Available: {', '.join(known_suites)}")
    known_ids = {t.id for t in tracks}
    if bad_ids := [tid for tid in wanted_ids if tid not in known_ids]:
        raise CardError(f"Unknown track(s): {', '.join(bad_ids)}. Run `run-card demo-e2e --list` to inspect tracks.")

    if not wanted_suites and not wanted_ids:
        return [t for t in tracks if include_opt_in or not t.opt_in]

    suite_set, id_set = set(wanted_suites), set(wanted_ids)
    return [t for t in tracks if t.id in id_set or (t.suite in suite_set and (include_opt_in or not t.opt_in))]


def format_tracks_table(tracks: list[DemoTrack]) -> str:
    """Format available demo-E2E tracks as a concise Markdown/CLI table."""
    lines = ["| Suite | Track ID | Apps | Currency / Lang | Opt-in | Title |", "|---|---|---|---|---|---|"]
    for t in tracks:
        lines.append(
            f"| `{t.suite}` | `{t.id}` | `{', '.join(t.apps)}` | {t.currency} / {t.lang} | {'yes' if t.opt_in else 'no'} | {t.title} |"
        )
    suites_n = len({t.suite for t in tracks})
    opt_n = sum(1 for t in tracks if t.opt_in)
    lines.append(f"\nTotal: {len(tracks)} track(s) across {suites_n} suite(s) ({opt_n} opt-in).")
    return "\n".join(lines)


def build_track_e2e_prompt(
    track: DemoTrack, branch: str, ssh_target: str, simulator: str,
    evidence_dir: Path, video_file_name: str, *,
    qa_accounts_path: Path | None = None, repo_dirs: list[tuple[str, Path]] | None = None,
    metro_ports: dict[str, int] | None = None,
) -> str:
    """Build a fresh-session video-recorded E2E prompt for a declarative DemoTrack."""
    remote_tmp = f"/tmp/demo-e2e-{track.id}"
    ports = ", ".join(f"{a}:{metro_ports[a]}" for a in track.apps if metro_ports and a in metro_ports)
    repos_block = (
        "## Local Repos (via --add-dir)\n" + "\n".join(f"- `{n}`: `{p}`" for n, p in repo_dirs) + "\n\n"
        if repo_dirs else ""
    )
    qa_note = (
        f"- Read local QA accounts at `{qa_accounts_path}` first. NEVER print passwords in reports, logs, or screenshots.\n"
        if qa_accounts_path and qa_accounts_path.exists()
        else "- NEVER print passwords in reports, logs, or screenshots.\n"
    )
    multi_app_note = (
        "- Multi-app track: switch apps with `agent-device open <second-app> --foreground` inside the SAME session — "
        "NEVER call `agent-device close` before `agent-device record stop` (closing discards the active recording).\n"
        if len(track.apps) > 1 else ""
    )
    caveats = ("## Domain Caveats\n" + "\n".join(f"- {c}" for c in track.caveats) + "\n\n") if track.caveats else ""
    steps = "\n".join(f"{i}. {s}" for i, s in enumerate(track.steps, start=1))
    return (
        f"You are running video-recorded demo E2E track `{track.id}` (suite `{track.suite}`, branch `{branch}`) "
        f"on Mac iOS Simulator '{simulator}' over SSH ({ssh_target}{f', Metro {ports}' if ports else ''}).\n\n"
        f"- **Title:** {track.title}\n- **Apps:** {', '.join(track.apps)}\n"
        f"- **Roles:** {track.roles}\n- **Currency / Lang:** {track.currency} / {track.lang}\n\n"
        f"{repos_block}{caveats}## Track Steps\n{steps}\n\n"
        f"## Video Recording & Execution Protocol\n{qa_note}{multi_app_note}"
        f"1. Run all Mac commands via: `ssh -o BatchMode=yes {ssh_target} '{MAC_ENV_PREFIX}; ...'`\n"
        f"2. Reset remote dir (`rm -rf {remote_tmp} && mkdir -p {remote_tmp}`) and open the app: `agent-device open <app> --foreground`\n"
        f"3. Start recording before steps: `agent-device record start {remote_tmp}/{video_file_name} --scope device --fps 15`\n"
        f"4. Execute every step (`press`/`fill`/`scroll --settle`) and capture per-step screenshots via "
        f"`agent-device screenshot {remote_tmp}/<NN>-<step-slug>.png`.\n"
        f"5. ALWAYS call `agent-device record stop` (retry once if `video_validator_compile_timeout`) BEFORE `agent-device close` "
        f"(never close before stopping, or the recording is discarded).\n"
        f"6. Copy BOTH videos and screenshots into `{evidence_dir}` via "
        f"`scp -o BatchMode=yes '{ssh_target}:{remote_tmp}/*.mp4' \"{evidence_dir}/\"` and "
        f"`scp -o BatchMode=yes '{ssh_target}:{remote_tmp}/*.png' \"{evidence_dir}/\"`. "
        f"Do NOT emit E2E VERDICT: PASS with 0 .mp4 video files saved in `{evidence_dir}`.\n"
        f"7. End your response with these exact four lines:\n"
        f"   E2E VERDICT: PASS | FAIL_PRODUCT | FAIL_ENV | BLOCKED\n"
        f"   FAILED STEP: <step or none>\n"
        f"   FOLLOW-UPS: <short bullets or none>\n"
        f"   LEFTOVERS: <qa leftovers or none>\n"
    )


def gap_cards_to_tracks(cards: list[Any], mac_repos: dict[str, str]) -> list[DemoTrack]:
    """Convert weekly demo-pack mobile cards with 0 E2E screenshots into DemoTracks."""
    tracks: list[DemoTrack] = []
    for card in cards:
        apps = [r for r in card.repos if r in mac_repos]
        if card.total_screenshots > 0 or not apps:
            continue
        tracks.append(DemoTrack(
            id=f"gap-{card.card_id}", suite="gaps", title=f"#{card.card_id} {card.title}",
            apps=apps, roles=card.role, currency="USD/COP", lang="EN",
            steps=card.demo_steps or [f"Verify merged card #{card.card_id}: {card.title}"],
            caveats=card.caveats,
        ))
    return tracks
