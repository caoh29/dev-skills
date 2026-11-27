#!/usr/bin/env python3
"""Download Odoo project.task attachments into a prompt batch's assets/ folder (read-only on Odoo).

Usage:
    python _workflow/fetch_attachments.py 3741 3742 --out C:/Users/crono/GIT/appxcale/opencode-prompts/reckn-2026-11-25-entertainer/assets
"""
from __future__ import annotations

import argparse
import base64
import os
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DEFAULT_WIKI = "C:/Users/crono/GIT/appxcale/llm-wiki"
INVALID_WIN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_filename(name: str, attachment_id: int) -> str:
    """Strip directory traversal and Windows-illegal characters from an Odoo attachment name."""
    base = Path(name.replace("\\", "/")).name.strip()
    cleaned = INVALID_WIN_CHARS.sub("_", base).strip(". ")
    return cleaned or f"attachment-{attachment_id}"


def load_odoo_client(wiki_dir: Path | None = None) -> Any:
    root = wiki_dir or Path(os.environ.get("LLM_WIKI", DEFAULT_WIKI))
    odoo_dir = root / "tools" / "odoo-api"
    if not (odoo_dir / "odoo.py").exists():
        raise RuntimeError(f"odoo.py not found at {odoo_dir}")
    if str(odoo_dir) not in sys.path:
        sys.path.insert(0, str(odoo_dir))
    from odoo import Odoo  # type: ignore[import-not-found]

    return Odoo()


def fetch_task_attachments(
    odoo: Any,
    card_ids: list[int],
    out_dir: Path,
    max_mb: float = 50.0,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Fetch metadata and download attachments for the given Odoo task IDs into out_dir/<card_id>/."""
    meta_rows = odoo.call(
        "ir.attachment",
        "search_read",
        [[["res_model", "=", "project.task"], ["res_id", "in", card_ids]]],
        {"fields": ["id", "name", "mimetype", "file_size", "res_id"]},
    )

    max_bytes = int(max_mb * 1024 * 1024)
    results: list[dict[str, Any]] = []

    for row in sorted(meta_rows, key=lambda r: (int(r["res_id"]), int(r["id"]))):
        att_id = int(row["id"])
        card_id = int(row["res_id"])
        size = int(row.get("file_size") or 0)
        filename = sanitize_filename(str(row.get("name") or ""), att_id)
        dest = out_dir / str(card_id) / filename

        if size > max_bytes:
            results.append({"card_id": card_id, "id": att_id, "path": dest, "size": size, "status": f"skipped (> {max_mb}MB)"})
            continue
        if dest.exists() and size > 0 and dest.stat().st_size == size:
            results.append({"card_id": card_id, "id": att_id, "path": dest, "size": size, "status": "cached"})
            continue
        if dry_run:
            results.append({"card_id": card_id, "id": att_id, "path": dest, "size": size, "status": "dry-run"})
            continue

        blob_rows = odoo.call("ir.attachment", "read", [[att_id]], {"fields": ["datas"]})
        raw_b64 = (blob_rows[0].get("datas") or "") if blob_rows else ""
        if not raw_b64:
            results.append({"card_id": card_id, "id": att_id, "path": dest, "size": 0, "status": "empty"})
            continue

        data = base64.b64decode(raw_b64)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        results.append({"card_id": card_id, "id": att_id, "path": dest, "size": len(data), "status": "downloaded"})

    return results


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Download Odoo project.task attachments into a prompt batch assets folder.")
    p.add_argument("card_ids", nargs="+", type=int, help="One or more Odoo task IDs")
    p.add_argument("--out", type=Path, required=True, help="Target assets directory (writes <out>/<card_id>/<file>)")
    p.add_argument("--max-mb", type=float, default=50.0, help="Skip attachments larger than this (default: 50)")
    p.add_argument("--dry-run", action="store_true", help="List attachments without downloading bytes")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    odoo = load_odoo_client()
    results = fetch_task_attachments(odoo, args.card_ids, args.out, max_mb=args.max_mb, dry_run=args.dry_run)
    if not results:
        print("No attachments found.")
        return 0
    for r in results:
        print(f"[{r['status']}] card={r['card_id']} id={r['id']} size={r['size']}B -> {r['path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
