"""Pure Markdown and standalone HTML renderers for weekly `run-card demo-pack`."""
from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from runcard.core.demo_pack import DemoCard, group_cards_by_role


def _file_uri(path: Path) -> str:
    return path.resolve().as_uri()


def render_demo_pack_md(
    project_name: str,
    since_date: str,
    generated_date: str,
    cards: list[DemoCard],
    qa_accounts_path: Path | None = None,
    demo_videos: list[tuple[str, Path, str]] | None = None,
) -> str:
    """Render a compact 1-page-ish Markdown demo script grouped by user role."""
    no_e2e = [c.card_id for c in cards if c.total_screenshots == 0]
    lines: list[str] = [
        f"# {project_name} Weekly Demo Pack ({since_date} -> {generated_date})",
        "",
        f"- **Cards shipped:** {len(cards)}",
        f"- **With E2E screenshots:** {len(cards) - len(no_e2e)}/{len(cards)}",
    ]
    if qa_accounts_path and qa_accounts_path.exists():
        lines.append(f"- **QA accounts:** `{qa_accounts_path}`")
    if no_e2e:
        lines.append(f"- **Manual dry-run needed (0 E2E screenshots):** {', '.join(f'`{cid}`' for cid in no_e2e)}")
    lines.extend(["", "## Thursday 15-Min Dry-Run Order", ""])

    for role, items in group_cards_by_role(cards):
        lines.append(f"### {role} ({len(items)})")
        lines.append("")
        for card in items:
            prs = ", ".join(card.prs) if card.prs else "-"
            repos = ", ".join(f"`{r}`" for r in card.repos)
            flag = " *(manual check: 0 E2E shots)*" if card.total_screenshots == 0 else f" ({card.total_screenshots} E2E shots)"
            lines.append(f"- [ ] **{card.card_id} — {card.title}** — {repos} ({prs}){flag}")
            for step in card.demo_steps:
                lines.append(f"  - {step}")
            for caveat in card.caveats:
                lines.append(f"  - Caveat: {caveat}")
            if card.screenshots:
                shot_links = " · ".join(f"[{p.name}]({_file_uri(p)})" for p in card.screenshots)
                lines.append(f"  - Key shots: {shot_links}")
        lines.append("")

    if demo_videos:
        lines.extend(["## Demo E2E Videos", ""])
        for track_id, mp4_path, label in demo_videos:
            badge = f" ({label})" if label else ""
            lines.append(f"- **{track_id}**{badge}: [{mp4_path.name}]({_file_uri(mp4_path)})")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_demo_pack_html(
    project_name: str,
    since_date: str,
    generated_date: str,
    cards: list[DemoCard],
    demo_videos: list[tuple[str, Path, str]] | None = None,
) -> str:
    """Render a self-contained HTML demo deck with dry-run checkboxes and screenshot gallery."""
    esc = html.escape
    no_e2e = [c.card_id for c in cards if c.total_screenshots == 0]
    sections: list[str] = []

    for role, items in group_cards_by_role(cards):
        card_html: list[str] = []
        for card in items:
            badge = (
                f'<span class="badge ok">{card.total_screenshots} shots</span>'
                if card.total_screenshots > 0
                else '<span class="badge warn">0 E2E shots — dry-run manually</span>'
            )
            steps_html = (
                "<ol>" + "".join(f"<li>{esc(s)}</li>" for s in card.demo_steps) + "</ol>"
                if card.demo_steps
                else '<p class="muted">No structured E2E steps found — check PR / decision record.</p>'
            )
            caveats_html = (
                '<div class="caveats"><strong>Watch out / Caveats:</strong><ul>'
                + "".join(f"<li>{esc(c)}</li>" for c in card.caveats)
                + "</ul></div>"
                if card.caveats
                else ""
            )
            shots_html = ""
            if card.screenshots:
                imgs = "".join(
                    f'<a href="{esc(_file_uri(p))}" target="_blank" title="{esc(p.name)}">'
                    f'<img src="{esc(_file_uri(p))}" alt="{esc(p.name)}" loading="lazy"/>'
                    f"<span>{esc(p.name)}</span></a>"
                    for p in card.screenshots
                )
                shots_html = f'<div class="gallery">{imgs}</div>'

            meta = f"{', '.join(card.repos)} · {', '.join(card.prs) or 'no PR tag'} · {card.last_merged_date}"
            cid = esc(card.card_id)
            card_html.append(
                f'<article class="card">'
                f'<label class="head"><input type="checkbox" data-card="{cid}"/>'
                f'<span class="cid">#{cid}</span> <strong>{esc(card.title)}</strong> {badge}</label>'
                f'<div class="meta">{esc(meta)}</div>'
                f"{steps_html}{caveats_html}{shots_html}"
                f"</article>"
            )
        sections.append(f'<section><h2>{esc(role)} ({len(items)})</h2>{"".join(card_html)}</section>')

    videos_section = ""
    if demo_videos:
        v_cards: list[str] = []
        for track_id, mp4_path, label in demo_videos:
            cls = "ok" if (label or "").upper() == "PASS" else "warn"
            badge_html = f'<span class="badge {cls}">{esc(label or "recorded")}</span>'
            uri = esc(_file_uri(mp4_path))
            v_cards.append(
                f'<article class="vcard">'
                f'<div class="vhead"><strong>{esc(track_id)}</strong> {badge_html}</div>'
                f'<video controls preload="metadata" src="{uri}"></video>'
                f'<a class="vlink" href="{uri}" target="_blank">{esc(mp4_path.name)}</a>'
                f"</article>"
            )
        videos_section = f'<section><h2>Demo E2E Videos ({len(demo_videos)})</h2><div class="videos">{"".join(v_cards)}</div></section>'

    warn_banner = (
        f'<div class="banner">Manual dry-run priority (0 E2E screenshots): {", ".join(esc(c) for c in no_e2e)}</div>'
        if no_e2e
        else ""
    )
    storage_key = f"demo-pack-{project_name}-{generated_date}"
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'/>"
        f"<title>{esc(project_name)} Demo Pack {esc(generated_date)}</title>"
        "<style>"
        "body{font-family:system-ui,-apple-system,sans-serif;background:#0f1117;color:#e6edf3;max-width:1100px;margin:0 auto;padding:24px;line-height:1.45}"
        "h1{margin:0 0 6px}h2{margin:28px 0 12px;border-bottom:1px solid #2a303c;padding-bottom:6px;color:#93c5fd}"
        ".sub{color:#9ca3af;margin-bottom:16px}.banner{background:#3b2608;border:1px solid #d97706;padding:10px 14px;border-radius:8px;margin-bottom:16px}"
        ".card{background:#161b22;border:1px solid #2a303c;border-radius:10px;padding:14px 16px;margin-bottom:14px}"
        ".head{display:flex;align-items:center;gap:8px;cursor:pointer;font-size:1.05rem}"
        ".cid{color:#60a5fa;font-weight:700}.meta{color:#9ca3af;font-size:.85rem;margin:4px 0 8px 24px}"
        ".badge{margin-left:auto;font-size:.75rem;padding:2px 8px;border-radius:999px}"
        ".badge.ok{background:#0f2e1f;color:#4ade80;border:1px solid #166534}"
        ".badge.warn{background:#3b2608;color:#fbbf24;border:1px solid #b45309}"
        "ol{margin:6px 0 8px 24px;padding-left:16px}.muted{color:#9ca3af;margin:6px 0 8px 24px}"
        ".caveats{background:#23181a;border-left:3px solid #f87171;padding:8px 12px;margin:8px 0 8px 24px;border-radius:4px;font-size:.9rem}"
        ".caveats ul{margin:4px 0 0;padding-left:18px}"
        ".gallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px;margin:10px 0 0 24px}"
        ".gallery a{display:flex;flex-direction:column;gap:4px;text-decoration:none;color:#9ca3af;font-size:.75rem}"
        ".gallery img{width:100%;height:260px;object-fit:cover;object-position:top;border-radius:6px;border:1px solid #2a303c;background:#090b10}"
        ".videos{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}"
        ".vcard{background:#161b22;border:1px solid #2a303c;border-radius:10px;padding:12px;display:flex;flex-direction:column;gap:8px}"
        ".vhead{display:flex;align-items:center;gap:8px;font-size:.95rem}"
        ".vcard video{width:100%;max-height:460px;border-radius:6px;border:1px solid #2a303c;background:#000}"
        ".vlink{color:#9ca3af;font-size:.78rem;text-decoration:none}"
        "</style></head><body>"
        f"<h1>{esc(project_name)} Weekly Demo Pack</h1>"
        f'<div class="sub">Window: {esc(since_date)} &rarr; {esc(generated_date)} · {len(cards)} card(s) shipped</div>'
        f"{warn_banner}{videos_section}{''.join(sections)}"
        f"<script>const K={storage_key!r};const s=JSON.parse(localStorage.getItem(K)||'{{}}');"
        "document.querySelectorAll('input[data-card]').forEach(cb=>{const id=cb.dataset.card;cb.checked=!!s[id];"
        "cb.addEventListener('change',()=>{s[id]=cb.checked;localStorage.setItem(K,JSON.stringify(s));});});"
        "</script></body></html>"
    )


def render_demo_e2e_summary(
    project_name: str, today: str, device: str, runtime_name: str, rows: list[dict[str, Any]]
) -> str:
    """Render concise Markdown summary report for `state/<project>/demo-<today>-e2e.md`."""
    passed = sum(1 for r in rows if r["verdict"] == "PASS")
    lines = [
        f"# {project_name} Demo E2E Summary ({today})", "",
        f"- **Simulator:** `{device}` · **Runtime:** `{runtime_name}` · **Passed:** {passed}/{len(rows)}", "",
        "| Suite | Track | Verdict | Failed Step | Videos | Shots | Evidence |",
        "|---|---|---|---|---:|---:|---|",
    ]
    for r in rows:
        lines.append(
            f"| `{r['suite']}` | `{r['id']}` | **{r['verdict']}** | {r['failed_step'] or 'none'} "
            f"| {r['videos']} | {r['shots']} | `{r['evidence_dir']}` |"
        )
    return "\n".join(lines).rstrip() + "\n"
