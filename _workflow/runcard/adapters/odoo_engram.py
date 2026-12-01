"""Odoo chatter/stage update adapter and Engram decision persistence adapter."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from runcard.adapters.shell import run
from runcard.constants import CardError
from runcard.core.config import wiki_root


def _odoo_python(wiki_dir: Path) -> str:
    venv_py = wiki_dir / "tools" / "odoo-api" / ".venv" / "Scripts" / "python.exe"
    return str(venv_py) if venv_py.exists() else sys.executable


def ship_update_odoo(
    cfg: dict[str, Any],
    project_id: int,
    card_id: str,
    stage_name: str,
    note_html: str,
) -> dict[str, Any]:
    """Post chatter note and move stage via llm-wiki tools/odoo-api/odoo.py, with read-back."""
    wiki_dir = wiki_root(cfg)
    odoo_dir = wiki_dir / "tools" / "odoo-api"
    if not (odoo_dir / "odoo.py").exists():
        raise CardError(f"odoo.py not found at {odoo_dir}")

    helper = (
        "import json, sys; "
        f"sys.path.insert(0, {str(odoo_dir)!r}); "
        "from odoo import Odoo; "
        "payload = json.loads(sys.stdin.read()); "
        "o = Odoo(); "
        "tid, pid = int(payload['card_id']), int(payload['project_id']); "
        "mid = o.post_note(tid, payload['note_html']); "
        "o.move_stage(tid, pid, payload['stage']); "
        "row = o.call('project.task', 'read', [[tid]], {'fields': ['stage_id', 'name']})[0]; "
        "print(json.dumps({'note_id': mid, 'note_body': o.note_body(mid), 'stage': row['stage_id'][1], 'name': row['name']}))"
    )
    payload = json.dumps(
        {"card_id": int(card_id), "project_id": int(project_id), "stage": stage_name, "note_html": note_html}
    )
    proc = subprocess.run(
        [_odoo_python(wiki_dir), "-c", helper],
        input=payload,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise CardError(f"Odoo update failed: {(proc.stderr or proc.stdout).strip()}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def save_engram_decision(title: str, body: str, project: str) -> tuple[bool, str]:
    """Best-effort `engram save` wrapper; returns (ok, message_or_reason)."""
    if not shutil.which("engram"):
        return False, "engram not installed"
    proc = run(
        ["engram", "save", title, body, "--type", "decision", "--project", project, "--scope", "project"],
        check=False,
    )
    if proc.returncode == 0:
        return True, title
    return False, (proc.stderr or proc.stdout).strip()
