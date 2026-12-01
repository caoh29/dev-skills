"""Read-only Odoo and Fathom adapters wrapping llm-wiki tools."""
from __future__ import annotations

import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from brief.adapters.git_gh import GhCLI, GitCLI
from brief.adapters.shell import memoize_factory
from brief.constants import SourceUnavailable, Sources
from brief.core.config import wiki_root


class OdooAdapter:
    """Wraps llm-wiki tools/odoo-api/odoo.py. Read-only calls only."""

    def __init__(self, wiki: Path) -> None:
        tool = Path(wiki) / "tools" / "odoo-api"
        if not (tool / "odoo.py").exists():
            raise SourceUnavailable(f"odoo.py not found under {tool}")
        sys.path.insert(0, str(tool))
        from odoo import Odoo  # type: ignore[import-not-found]
        self.o = Odoo()

    def current_user(self) -> dict[str, Any]:
        row = self.o.call("res.users", "read", [[self.o.uid]], {"fields": ["name"]})[0]
        return {"id": self.o.uid, "name": row.get("name")}

    def project_name(self, project_id: int) -> str:
        return self.o.project_name(project_id)

    @staticmethod
    def _flat(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {"id": row["id"], "name": row["name"], "stage": row["stage_id"][1] if row.get("stage_id") else ""}
            for row in rows
        ]

    def cards(self, project_id: int, user_id: int) -> list[dict[str, Any]]:
        rows = self.o.call(
            "project.task",
            "search_read",
            [[["project_id", "=", project_id], ["user_ids", "in", [user_id]]]],
            {"fields": ["id", "name", "stage_id"], "order": "id desc"},
        )
        return self._flat(rows)

    def unassigned_cards(self, project_id: int, stage_names: list[str]) -> list[dict[str, Any]]:
        wanted = {s.strip().lower() for s in stage_names}
        ids = [s["id"] for s in self.o.stages(project_id) if s["name"].strip().lower() in wanted]
        if not ids:
            return []
        rows = self.o.call(
            "project.task",
            "search_read",
            [[["project_id", "=", project_id], ["user_ids", "=", False], ["stage_id", "in", ids]]],
            {"fields": ["id", "name", "stage_id"], "order": "id desc"},
        )
        return self._flat(rows)

    def hours(self, project_id: int, user_id: int, start: date, end: date) -> float:
        rows = self.o.call(
            "account.analytic.line",
            "search_read",
            [[
                ["user_id", "=", user_id],
                ["project_id", "=", project_id],
                ["date", ">=", start.isoformat()],
                ["date", "<=", end.isoformat()],
            ]],
            {"fields": ["unit_amount"]},
        )
        return round(sum(row.get("unit_amount") or 0.0 for row in rows), 2)


class FathomAdapter:
    """Wraps llm-wiki tools/fathom-api/fathom.py. Metadata only: no summary, no transcript."""

    def __init__(self, wiki: Path) -> None:
        tool = Path(wiki) / "tools" / "fathom-api"
        if not (tool / "fathom.py").exists():
            raise SourceUnavailable(f"fathom.py not found under {tool}")
        sys.path.insert(0, str(tool))
        import fathom  # type: ignore[import-not-found]
        self.f = fathom
        self.accounts = {acc.label: acc for acc in fathom.load_accounts()}

    def meetings(self, account: str, since: datetime) -> list[dict[str, Any]]:
        acc = self.accounts.get(account)
        if acc is None:
            raise SourceUnavailable(f"account {account!r} not configured (have: {', '.join(self.accounts)})")
        try:
            client = self.f.FathomClient(acc)
            rows: list[dict[str, Any]] = []
            for rec in client.iter_recordings(
                since.astimezone(timezone.utc).isoformat(),
                include_summary=False,
                include_transcript=False,
            ):
                norm = self.f.normalize(rec, account)
                rows.append({"id": norm["fathom_id"], "title": norm["title"], "started_at": norm["started_at"]})
        except self.f.FathomError as exc:
            raise SourceUnavailable(str(exc)) from exc
        rows.sort(key=lambda row: row.get("started_at") or "", reverse=True)
        return rows


def default_sources(cfg: dict[str, Any]) -> Sources:
    """Build default read-only source adapters with memoized Odoo/Fathom clients."""
    wiki = wiki_root(cfg)
    return Sources(
        odoo=memoize_factory(lambda: OdooAdapter(wiki)),
        git=GitCLI(),
        gh=GhCLI(),
        fathom=memoize_factory(lambda: FathomAdapter(wiki)),
    )
