#!/usr/bin/env python3
"""Deterministic morning brief collector. No LLM, read-only against every source.

Gathers, per project in projects.yaml:
  - Camilo's Odoo cards grouped by stage, plus unassigned Intake / Current Sprint cards
    (the Odoo user is resolved from the API session, never hardcoded);
  - his git commits since the window start, per repo, with the current branch and
    ahead/behind of the integration branch (local refs; run `git fetch` for fresh numbers);
  - open PRs (`gh pr list --author @me`) per repo, when gh is installed;
  - new Fathom meetings (titles and ids only) per configured account;
  - timesheet hours on the project for last week (Sun-Sat) and this week so far.

Every source degrades on its own: a failure writes `> source X unavailable: <reason>`
and the run continues. Nothing here writes to Odoo, Fathom, GitHub or git.

Usage:
    python collect_brief.py --project reckn|nomina|buyer|all [--since ISO] [--out PATH|-]

The wiki root (for llm-wiki tools/odoo-api/odoo.py and tools/fathom-api/fathom.py) is
env LLM_WIKI, else `wiki_root_default` in projects.yaml. Credentials stay in the wiki's
gitignored .env files; this script never reads or prints them itself.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import yaml

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
DEFAULT_CONFIG = HERE / "projects.yaml"
DEFAULT_STATE = REPO_ROOT / "state"

ODOO_URL = "https://odoo.appxcale.com"
TASK_ACTION = 198  # "All Tasks" action; same constant odoo.py uses for task_url()

MAX_PER_STAGE = 10
MAX_UNASSIGNED = 12
MAX_COMMITS = 10
MAX_PRS = 10
MAX_MEETINGS = 15
NAME_WIDTH = 80
REASON_WIDTH = 200


class SourceUnavailable(RuntimeError):
    """A source could not answer. The message is shown to the user, so keep it secret-free."""


@dataclass
class Sources:
    odoo: Callable[[], Any]     # factory: builds an Odoo adapter (may raise)
    git: Any
    gh: Any
    fathom: Callable[[], Any]   # factory: builds a Fathom adapter (may raise)


# ----------------------------------------------------------------- config / paths

def load_config(path: Path | str = DEFAULT_CONFIG) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def wiki_root(cfg: dict) -> Path:
    env = os.environ.get("LLM_WIKI")
    if env:
        return Path(env)
    return Path(cfg.get("wiki_root_default", "C:/Users/crono/GIT/appxcale/llm-wiki"))


def task_url(project_id: int, task_id: int) -> str:
    return f"{ODOO_URL}/odoo/action-{TASK_ACTION}/{project_id}/tasks/{task_id}"


# ----------------------------------------------------------------- time

_GEN_RE = re.compile(r"^generated_at:\s*(\S+)\s*$", re.MULTILINE)


def _parse_dt(value: str, tz) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=tz)


def resolve_since(state_dir: Path, now: datetime, explicit: str | None = None) -> datetime:
    """Window start: --since, else the newest earlier brief's generated_at, else now-24h.

    Today's brief is ignored: it is the file this run replaces, and using it would
    shrink the window to the minutes since the last re-run.
    """
    if explicit:
        return _parse_dt(explicit, now.tzinfo)
    today = f"brief-{now.date().isoformat()}.md"
    briefs = sorted(p for p in Path(state_dir).glob("brief-*.md") if p.name != today) \
        if Path(state_dir).exists() else []
    for brief in reversed(briefs):
        try:
            head = brief.read_text(encoding="utf-8")[:1024]
        except OSError:
            continue
        m = _GEN_RE.search(head)
        if m:
            try:
                return _parse_dt(m.group(1), now.tzinfo)
            except ValueError:
                continue
    return now - timedelta(hours=24)


def last_week_range(today: date) -> tuple[date, date]:
    """The previous Sunday-to-Saturday week (Odoo's week, see ways-of-working)."""
    this_sunday = today - timedelta(days=(today.weekday() + 1) % 7)
    start = this_sunday - timedelta(days=7)
    return start, start + timedelta(days=6)


def this_week_start(today: date) -> date:
    return today - timedelta(days=(today.weekday() + 1) % 7)


# ----------------------------------------------------------------- rendering helpers

def _short(text: Any, width: int = NAME_WIDTH) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= width else s[: width - 1] + "…"


def _unavailable(source: str, err: BaseException | str) -> str:
    return f"> source {source} unavailable: {_short(err, REASON_WIDTH)}"


def _more(total: int, shown: int) -> list[str]:
    return [f"- … {total - shown} more"] if total > shown else []


# ----------------------------------------------------------------- sections

def _odoo_section(key: str, cfg: dict, sources: Sources, now: datetime) -> list[str]:
    proj = cfg["projects"][key]
    pid = proj["odoo_project_id"]
    out = [f"## Odoo — {proj['odoo_project_name']} (project {pid})", ""]
    try:
        odoo = sources.odoo()
        user = odoo.current_user()
    except Exception as e:  # noqa: BLE001 — every source degrades on its own
        return out + [_unavailable("odoo", e), ""]

    out.append(f"User (from API session): {user.get('name')} (uid {user.get('id')})")
    try:
        live_name = odoo.project_name(pid)
        if live_name != proj["odoo_project_name"]:
            out.append(f"> STALE: projects.yaml says project {pid} is \"{proj['odoo_project_name']}\" "
                       f"but Odoo returns \"{live_name}\". Propose a projects.yaml fix.")
    except Exception as e:  # noqa: BLE001
        out.append(_unavailable("odoo:project_name", e))
    out.append("")

    stages = cfg.get("stages", [])
    closed = {s.lower() for s in cfg.get("closed_stages", [])}
    try:
        cards = odoo.cards(pid, user.get("id"))
        groups: dict[str, list[dict]] = {s.lower(): [] for s in stages}
        other: list[dict] = []
        for c in cards:
            st = (c.get("stage") or "").strip().lower()
            if st in closed:
                continue
            (groups[st] if st in groups else other).append(c)
        out.append("### My cards by stage")
        for s in stages:
            rows = groups[s.lower()]
            out.append(f"**{s}** ({len(rows)})")
            for c in rows[:MAX_PER_STAGE]:
                out.append(f"- [#{c['id']}]({task_url(pid, c['id'])}) {_short(c.get('name'))}")
            out += _more(len(rows), MAX_PER_STAGE)
        if other:
            out.append(f"**Other open stages** ({len(other)})")
            for c in other[:MAX_PER_STAGE]:
                out.append(f"- [#{c['id']}]({task_url(pid, c['id'])}) [{c.get('stage')}] {_short(c.get('name'))}")
            out += _more(len(other), MAX_PER_STAGE)
        out.append("")
    except Exception as e:  # noqa: BLE001
        out += [_unavailable("odoo:cards", e), ""]

    unassigned_stages = cfg.get("unassigned_stages", ["Intake", "Current Sprint"])
    try:
        rows = odoo.unassigned_cards(pid, unassigned_stages)
        out.append(f"### Unassigned in {' / '.join(unassigned_stages)} ({len(rows)})")
        for c in rows[:MAX_UNASSIGNED]:
            out.append(f"- [#{c['id']}]({task_url(pid, c['id'])}) [{c.get('stage')}] {_short(c.get('name'))}")
        out += _more(len(rows), MAX_UNASSIGNED)
        out.append("")
    except Exception as e:  # noqa: BLE001
        out += [_unavailable("odoo:unassigned", e), ""]

    try:
        lw_start, lw_end = last_week_range(now.date())
        tw_start = this_week_start(now.date())
        last = odoo.hours(pid, user.get("id"), lw_start, lw_end)
        cur = odoo.hours(pid, user.get("id"), tw_start, now.date())
        out.append("### Timesheets (mine, this project)")
        out.append(f"- Last week {lw_start.isoformat()}..{lw_end.isoformat()}: {float(last):.1f} h")
        out.append(f"- This week {tw_start.isoformat()}..{now.date().isoformat()}: {float(cur):.1f} h")
        out.append("")
    except Exception as e:  # noqa: BLE001
        out += [_unavailable("odoo:timesheets", e), ""]
    return out


def _git_section(key: str, cfg: dict, sources: Sources, since: datetime) -> list[str]:
    emails = cfg.get("owner", {}).get("git_emails", [])
    out = [f"## Git — my commits since {since.isoformat(timespec='minutes')}", ""]
    for repo in cfg["projects"][key]["repos"]:
        name, path, integ = repo["name"], repo["path"], repo["integration_branch"]
        try:
            branch = sources.git.current_branch(path)
            try:
                ahead, behind = sources.git.ahead_behind(path, f"origin/{integ}")
                ab = f"+{ahead}/-{behind} vs origin/{integ}"
            except SourceUnavailable as e:
                ab = f"ahead/behind vs origin/{integ} unknown ({_short(e, 80)})"
            commits = sources.git.commits(path, since, emails)
        except Exception as e:  # noqa: BLE001
            out += [f"### {name}", _unavailable(f"git:{name}", e), ""]
            continue
        out.append(f"### {name} — on `{branch}`, {ab}, {len(commits)} commit(s)")
        for c in commits[:MAX_COMMITS]:
            out.append(f"- {c.get('sha')} {str(c.get('date', ''))[:16]} {_short(c.get('subject'))}")
        out += _more(len(commits), MAX_COMMITS)
        out.append("")
    return out


def _gh_section(key: str, cfg: dict, sources: Sources) -> list[str]:
    out = ["## Open PRs (gh --author @me)", ""]
    repos = cfg["projects"][key]["repos"]
    errors: dict[str, str] = {}
    lines: list[str] = []
    for repo in repos:
        try:
            prs = sources.gh.open_prs(repo["path"])
        except Exception as e:  # noqa: BLE001
            errors[repo["name"]] = str(e)
            continue
        for pr in prs[:MAX_PRS]:
            draft = " (draft)" if pr.get("draft") else ""
            lines.append(f"- {repo['name']} #{pr.get('number')}{draft} {pr.get('head')} -> {pr.get('base')}: "
                         f"{_short(pr.get('title'), 70)} {pr.get('url', '')}")
    if errors and len(errors) == len(repos) and len(set(errors.values())) == 1:
        out.append(_unavailable("gh", next(iter(errors.values()))))
    else:
        out += [_unavailable(f"gh:{n}", r) for n, r in errors.items()]
        out += lines or ["- none"]
    out.append("")
    return out


def _fathom_section(key: str, cfg: dict, sources: Sources, since: datetime) -> list[str]:
    accounts = cfg["projects"][key].get("fathom_accounts", [])
    out = [f"## Fathom — new meetings since {since.isoformat(timespec='minutes')} (titles/ids only, "
           "not filtered by project)", ""]
    try:
        fathom = sources.fathom()
    except Exception as e:  # noqa: BLE001
        return out + [_unavailable("fathom", e), ""]
    for acct in accounts:
        try:
            meetings = fathom.meetings(acct, since)
        except Exception as e:  # noqa: BLE001
            out.append(_unavailable(f"fathom:{acct}", e))
            continue
        out.append(f"**{acct}** ({len(meetings)})")
        for m in meetings[:MAX_MEETINGS]:
            out.append(f"- {str(m.get('started_at') or '')[:16]} `{m.get('id')}` {_short(m.get('title'), 70)}")
        out += _more(len(meetings), MAX_MEETINGS)
    out.append("")
    return out


def build_brief(key: str, cfg: dict, sources: Sources, since: datetime, now: datetime) -> str:
    lines = [
        "---",
        f"project: {key}",
        f"generated_at: {now.isoformat(timespec='seconds')}",
        f"since: {since.isoformat(timespec='seconds')}",
        "generator: _workflow/collect_brief.py",
        "---",
        "",
        f"# Brief — {key} — {now.date().isoformat()}",
        "",
    ]
    lines += _odoo_section(key, cfg, sources, now)
    lines += _git_section(key, cfg, sources, since)
    lines += _gh_section(key, cfg, sources)
    lines += _fathom_section(key, cfg, sources, since)
    return "\n".join(lines).rstrip() + "\n"


# ----------------------------------------------------------------- real adapters

def _run(cmd: list[str], cwd: str | None = None, timeout: int = 30) -> str:
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout)
    except FileNotFoundError as e:
        raise SourceUnavailable(f"{cmd[0]} not installed") from e
    except subprocess.TimeoutExpired as e:
        raise SourceUnavailable(f"{cmd[0]} timed out after {timeout}s") from e
    if proc.returncode != 0:
        raise SourceUnavailable((proc.stderr or proc.stdout or f"exit {proc.returncode}").strip().splitlines()[0])
    return proc.stdout


class GitCLI:
    """Read-only git: log, rev-parse, rev-list. Never fetches, checks out or writes."""

    def _check(self, path: str) -> None:
        if not Path(path).is_dir():
            raise SourceUnavailable(f"path not found: {path}")

    def current_branch(self, path: str) -> str:
        self._check(path)
        return _run(["git", "-C", path, "branch", "--show-current"]).strip() or "(detached)"

    def ahead_behind(self, path: str, ref: str) -> tuple[int, int]:
        self._check(path)
        out = _run(["git", "-C", path, "rev-list", "--left-right", "--count", f"HEAD...{ref}"]).split()
        return int(out[0]), int(out[1])

    def commits(self, path: str, since: datetime, emails: list[str]) -> list[dict]:
        self._check(path)
        cmd = ["git", "-C", path, "log", "--all", "--no-merges", "--date-order",
               f"--since={since.isoformat()}", "--format=%h%x1f%cI%x1f%s"]
        cmd += [f"--author={e}" for e in emails]
        rows = []
        for line in _run(cmd).splitlines():
            parts = line.split("\x1f")
            if len(parts) == 3:
                rows.append({"sha": parts[0], "date": parts[1], "subject": parts[2]})
        return rows


class GhCLI:
    def open_prs(self, path: str) -> list[dict]:
        if not shutil.which("gh"):
            raise SourceUnavailable("gh not installed")
        if not Path(path).is_dir():
            raise SourceUnavailable(f"path not found: {path}")
        raw = _run(["gh", "pr", "list", "--author", "@me", "--state", "open", "--limit", "30",
                    "--json", "number,title,headRefName,baseRefName,url,isDraft"], cwd=path, timeout=45)
        return [{"number": p["number"], "title": p["title"], "head": p["headRefName"],
                 "base": p["baseRefName"], "url": p["url"], "draft": p.get("isDraft", False)}
                for p in json.loads(raw or "[]")]


class OdooAdapter:
    """Wraps llm-wiki tools/odoo-api/odoo.py. Read-only calls only."""

    def __init__(self, wiki: Path) -> None:
        tool = Path(wiki) / "tools" / "odoo-api"
        if not (tool / "odoo.py").exists():
            raise SourceUnavailable(f"odoo.py not found under {tool}")
        sys.path.insert(0, str(tool))
        from odoo import Odoo  # type: ignore  # noqa: E402
        self.o = Odoo()

    def current_user(self) -> dict:
        row = self.o.call("res.users", "read", [[self.o.uid]], {"fields": ["name"]})[0]
        return {"id": self.o.uid, "name": row.get("name")}

    def project_name(self, project_id: int) -> str:
        return self.o.project_name(project_id)

    @staticmethod
    def _flat(rows: list[dict]) -> list[dict]:
        return [{"id": r["id"], "name": r["name"], "stage": r["stage_id"][1] if r.get("stage_id") else ""}
                for r in rows]

    def cards(self, project_id: int, user_id: int) -> list[dict]:
        rows = self.o.call("project.task", "search_read",
                           [[["project_id", "=", project_id], ["user_ids", "in", [user_id]]]],
                           {"fields": ["id", "name", "stage_id"], "order": "id desc"})
        return self._flat(rows)

    def unassigned_cards(self, project_id: int, stage_names: list[str]) -> list[dict]:
        wanted = {s.strip().lower() for s in stage_names}
        ids = [s["id"] for s in self.o.stages(project_id) if s["name"].strip().lower() in wanted]
        if not ids:
            return []
        rows = self.o.call("project.task", "search_read",
                           [[["project_id", "=", project_id], ["user_ids", "=", False],
                             ["stage_id", "in", ids]]],
                           {"fields": ["id", "name", "stage_id"], "order": "id desc"})
        return self._flat(rows)

    def hours(self, project_id: int, user_id: int, start: date, end: date) -> float:
        rows = self.o.call("account.analytic.line", "search_read",
                           [[["user_id", "=", user_id], ["project_id", "=", project_id],
                             ["date", ">=", start.isoformat()], ["date", "<=", end.isoformat()]]],
                           {"fields": ["unit_amount"]})
        return round(sum(r.get("unit_amount") or 0.0 for r in rows), 2)


class FathomAdapter:
    """Wraps llm-wiki tools/fathom-api/fathom.py. Metadata only: no summary, no transcript."""

    def __init__(self, wiki: Path) -> None:
        tool = Path(wiki) / "tools" / "fathom-api"
        if not (tool / "fathom.py").exists():
            raise SourceUnavailable(f"fathom.py not found under {tool}")
        sys.path.insert(0, str(tool))
        import fathom  # type: ignore  # noqa: E402
        self.f = fathom
        self.accounts = {a.label: a for a in fathom.load_accounts()}

    def meetings(self, account: str, since: datetime) -> list[dict]:
        acc = self.accounts.get(account)
        if acc is None:
            raise SourceUnavailable(f"account {account!r} not configured (have: {', '.join(self.accounts)})")
        try:
            client = self.f.FathomClient(acc)
            rows = []
            for rec in client.iter_recordings(since.astimezone(timezone.utc).isoformat(),
                                              include_summary=False, include_transcript=False):
                n = self.f.normalize(rec, account)
                rows.append({"id": n["fathom_id"], "title": n["title"], "started_at": n["started_at"]})
        except self.f.FathomError as e:
            raise SourceUnavailable(str(e)) from e
        rows.sort(key=lambda r: r.get("started_at") or "", reverse=True)
        return rows


def _memo(factory: Callable[[], Any]) -> Callable[[], Any]:
    """Build once; replay the same result or the same failure for every project."""
    cache: dict[str, Any] = {}

    def get():
        if "v" not in cache and "e" not in cache:
            try:
                cache["v"] = factory()
            except Exception as e:  # noqa: BLE001
                cache["e"] = e
        if "e" in cache:
            raise cache["e"]
        return cache["v"]
    return get


def default_sources(cfg: dict) -> Sources:
    wiki = wiki_root(cfg)
    return Sources(odoo=_memo(lambda: OdooAdapter(wiki)), git=GitCLI(), gh=GhCLI(),
                   fathom=_memo(lambda: FathomAdapter(wiki)))


# ----------------------------------------------------------------- CLI

def main(argv: list[str] | None = None, sources: Sources | None = None,
         now: datetime | None = None, config_path: Path | str = DEFAULT_CONFIG) -> int:
    cfg = load_config(config_path)
    keys = list(cfg["projects"])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", required=True, choices=keys + ["all"])
    ap.add_argument("--since", help="window start (ISO date or datetime); default: last brief or 24h")
    ap.add_argument("--out", help="output file, or '-' for stdout; with --project all, a directory or '-'")
    ap.add_argument("--state-dir", default=str(DEFAULT_STATE), help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    now = now or datetime.now().astimezone()
    sources = sources or default_sources(cfg)
    state = Path(args.state_dir)
    selected = keys if args.project == "all" else [args.project]

    for key in selected:
        since = resolve_since(state / key, now, args.since)
        text = build_brief(key, cfg, sources, since, now)
        if args.out == "-":
            sys.stdout.write(text + "\n")
            continue
        if args.out and args.project != "all":
            target = Path(args.out)
        elif args.out:
            target = Path(args.out) / key / f"brief-{now.date().isoformat()}.md"
        else:
            target = state / key / f"brief-{now.date().isoformat()}.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"wrote {target}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
