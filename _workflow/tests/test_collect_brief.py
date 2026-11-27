"""Behaviour tests for collect_brief.py. Every external source is a fake."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

import collect_brief as cb

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 11, 12, 7, 0, tzinfo=TZ)  # a Thursday
CONFIG_PATH = Path(__file__).resolve().parent.parent / "projects.yaml"


# ----------------------------------------------------------------- fakes

class FakeOdoo:
    def __init__(self, cards=None, unassigned=None, hours=None, project_name="Reck'N"):
        self._cards = cards or []
        self._unassigned = unassigned or []
        self._hours = hours or {}
        self._project_name = project_name
        self.calls = []

    def current_user(self):
        return {"id": 7, "name": "Camilo Ordoñez"}

    def project_name(self, project_id):
        return self._project_name

    def cards(self, project_id, user_id):
        self.calls.append(("cards", project_id, user_id))
        return self._cards

    def unassigned_cards(self, project_id, stage_names):
        self.calls.append(("unassigned", project_id, tuple(stage_names)))
        return self._unassigned

    def hours(self, project_id, user_id, start, end):
        return self._hours.get((start, end), 0.0)


class FakeGit:
    def __init__(self, commits=None, branch="dev", ahead_behind=(0, 0), fail=None):
        self._commits = commits or {}
        self._branch = branch
        self._ab = ahead_behind
        self._fail = fail or set()
        self.seen_emails = None
        self.seen_since = None

    def commits(self, path, since, emails):
        if path in self._fail:
            raise cb.SourceUnavailable("not a git repository")
        self.seen_emails = list(emails)
        self.seen_since = since
        return self._commits.get(path, [])

    def current_branch(self, path):
        if path in self._fail:
            raise cb.SourceUnavailable("not a git repository")
        return self._branch

    def ahead_behind(self, path, ref):
        if path in self._fail:
            raise cb.SourceUnavailable("not a git repository")
        return self._ab


class FakeGh:
    def __init__(self, prs=None, error=None):
        self._prs = prs or {}
        self._error = error

    def open_prs(self, path):
        if self._error:
            raise cb.SourceUnavailable(self._error)
        return self._prs.get(path, [])


class FakeFathom:
    def __init__(self, meetings=None, fail_accounts=()):
        self._meetings = meetings or {}
        self._fail = set(fail_accounts)

    def meetings(self, account, since):
        if account in self._fail:
            raise cb.SourceUnavailable("bad key")
        return self._meetings.get(account, [])


def boom():
    raise RuntimeError("Missing .env")


def make_sources(odoo=None, git=None, gh=None, fathom=None):
    return cb.Sources(
        odoo=(lambda: odoo) if odoo is not None else boom,
        git=git or FakeGit(),
        gh=gh or FakeGh(),
        fathom=(lambda: fathom) if fathom is not None else (lambda: FakeFathom()),
    )


@pytest.fixture
def cfg():
    return cb.load_config(CONFIG_PATH)


def reckn_paths(cfg):
    return [r["path"] for r in cfg["projects"]["reckn"]["repos"]]


# ----------------------------------------------------------------- config

def test_config_holds_the_three_agreed_projects(cfg):
    projects = cfg["projects"]
    assert set(projects) == {"reckn", "nomina", "buyer"}
    assert projects["reckn"]["odoo_project_id"] == 2
    assert projects["nomina"]["odoo_project_id"] == 12  # NOT 33 (empty Alianpro board)
    assert projects["nomina"]["odoo_project_name"] == "Mi Nomina"
    assert projects["buyer"]["odoo_project_id"] == 14
    assert {p["branch_prefix"] for p in projects.values()} == {"RECKN", "", "BUYER"}  # nomina: no prefix


def test_config_integration_branches_match_the_agreed_design(cfg):
    branches = {r["name"]: r["integration_branch"]
                for p in cfg["projects"].values() for r in p["repos"]}
    assert branches["reckn-backend"] == "dev"
    assert branches["dashboard"] == "dev"
    assert branches["reckn-host-app"] == "dev"
    assert branches["customer-expo"] == "dev"
    assert branches["customer-web"] == "main"
    assert branches["mi-nomina"] == "main"
    for name in ("888buyer-backend", "888buyer-frontend", "888buyer-web"):
        assert branches[name] == "stable"
    assert "cw-link" not in branches


# ----------------------------------------------------------------- since

def test_since_defaults_to_24h_without_a_previous_brief(tmp_path):
    assert cb.resolve_since(tmp_path, NOW) == NOW - timedelta(hours=24)


def test_since_uses_the_latest_previous_brief_generated_at(tmp_path):
    (tmp_path / "brief-2026-11-10.md").write_text(
        "---\nproject: reckn\ngenerated_at: 2026-11-10T07:00:00-05:00\n---\n", encoding="utf-8")
    (tmp_path / "brief-2026-11-11.md").write_text(
        "---\nproject: reckn\ngenerated_at: 2026-11-11T08:30:00-05:00\n---\n", encoding="utf-8")
    assert cb.resolve_since(tmp_path, NOW) == datetime(2026, 11, 11, 8, 30, tzinfo=TZ)


def test_explicit_since_wins_and_accepts_a_bare_date(tmp_path):
    got = cb.resolve_since(tmp_path, NOW, explicit="2026-11-01")
    assert got.date() == date(2026, 11, 1)
    assert got.tzinfo is not None


def test_previous_brief_without_header_falls_back_to_24h(tmp_path):
    (tmp_path / "brief-2026-11-11.md").write_text("no header", encoding="utf-8")
    assert cb.resolve_since(tmp_path, NOW) == NOW - timedelta(hours=24)


def test_last_week_is_the_previous_sunday_to_saturday():
    assert cb.last_week_range(date(2026, 11, 12)) == (date(2026, 11, 1), date(2026, 11, 7))
    # On a Sunday, "last week" is the week that ended yesterday.
    assert cb.last_week_range(date(2026, 11, 8)) == (date(2026, 11, 1), date(2026, 11, 7))


# ----------------------------------------------------------------- brief body

def test_brief_has_a_generated_at_header(cfg):
    text = cb.build_brief("reckn", cfg, make_sources(odoo=FakeOdoo()), NOW - timedelta(hours=24), NOW)
    assert text.startswith("---\n")
    assert "generated_at: 2026-11-12T07:00:00-05:00" in text
    assert "project: reckn" in text


def test_cards_are_grouped_by_stage_in_board_order_case_insensitively(cfg):
    odoo = FakeOdoo(cards=[
        {"id": 3590, "name": "Tip shows as dollars", "stage": "In review"},
        {"id": 3588, "name": "Report fees", "stage": "In Progress"},
        {"id": 3521, "name": "New idea", "stage": "Intake"},
        {"id": 100, "name": "Old shipped", "stage": "Done"},
    ])
    text = cb.build_brief("reckn", cfg, make_sources(odoo=odoo), NOW - timedelta(days=1), NOW)
    intake = text.index("#3521")
    progress = text.index("#3588")
    review = text.index("#3590")
    assert intake < progress < review
    assert "#100" not in text  # closed stages never listed
    assert "Camilo Ordoñez" in text  # user resolved from the session, not hardcoded


def test_unassigned_intake_and_current_sprint_are_listed(cfg):
    odoo = FakeOdoo(unassigned=[{"id": 3600, "name": "Nobody owns me", "stage": "Current Sprint"}])
    text = cb.build_brief("reckn", cfg, make_sources(odoo=odoo), NOW - timedelta(days=1), NOW)
    assert "#3600" in text
    assert ("unassigned", 2, ("Intake", "Current Sprint")) in odoo.calls


def test_card_links_use_the_project_board(cfg):
    odoo = FakeOdoo(cards=[{"id": 3588, "name": "Report fees", "stage": "In Progress"}])
    text = cb.build_brief("reckn", cfg, make_sources(odoo=odoo), NOW - timedelta(days=1), NOW)
    assert "https://odoo.appxcale.com/odoo/action-198/2/tasks/3588" in text


def test_long_stage_lists_are_capped(cfg):
    cards = [{"id": i, "name": f"card {i}", "stage": "Backlog"} for i in range(1, 41)]
    text = cb.build_brief("reckn", cfg, make_sources(odoo=FakeOdoo(cards=cards)), NOW - timedelta(days=1), NOW)
    assert "#40" not in text
    assert "more" in text


def test_odoo_failure_degrades_gracefully_and_other_sources_still_run(cfg):
    path = reckn_paths(cfg)[0]
    git = FakeGit(commits={path: [{"sha": "abc1234", "date": "2026-11-11T10:00:00-05:00",
                                   "subject": "fix(x): y (RECKN-1)"}]})
    text = cb.build_brief("reckn", cfg, make_sources(git=git), NOW - timedelta(days=1), NOW)
    assert "> source odoo unavailable: Missing .env" in text
    assert "abc1234" in text


def test_project_name_drift_is_flagged(cfg):
    odoo = FakeOdoo(project_name="Something Else")
    text = cb.build_brief("reckn", cfg, make_sources(odoo=odoo), NOW - timedelta(days=1), NOW)
    assert "STALE" in text
    assert "Something Else" in text


def test_hours_for_last_week_are_reported(cfg):
    odoo = FakeOdoo(hours={(date(2026, 11, 1), date(2026, 11, 7)): 31.5})
    text = cb.build_brief("reckn", cfg, make_sources(odoo=odoo), NOW - timedelta(days=1), NOW)
    assert "31.5 h" in text
    assert "2026-11-01" in text


def test_git_uses_both_author_emails_and_the_since_window(cfg):
    git = FakeGit()
    since = NOW - timedelta(days=2)
    cb.build_brief("reckn", cfg, make_sources(odoo=FakeOdoo(), git=git), since, NOW)
    assert set(git.seen_emails) == {"cronox20@hotmail.com", "cronox20@gmail.com"}
    assert git.seen_since == since


def test_git_reports_branch_and_ahead_behind_of_integration(cfg):
    git = FakeGit(branch="RECKN-3588-sales-report-fees", ahead_behind=(3, 12))
    text = cb.build_brief("reckn", cfg, make_sources(odoo=FakeOdoo(), git=git), NOW - timedelta(days=1), NOW)
    assert "RECKN-3588-sales-report-fees" in text
    assert "+3/-12 vs origin/dev" in text
    assert "vs origin/main" in text  # customer-web integrates on main


def test_one_broken_repo_does_not_hide_the_others(cfg):
    paths = reckn_paths(cfg)
    git = FakeGit(fail={paths[0]},
                  commits={paths[1]: [{"sha": "def5678", "date": "2026-11-11T09:00:00-05:00",
                                       "subject": "feat(d): z"}]})
    text = cb.build_brief("reckn", cfg, make_sources(odoo=FakeOdoo(), git=git), NOW - timedelta(days=1), NOW)
    assert "> source git:reckn-backend unavailable: not a git repository" in text
    assert "def5678" in text


def test_open_prs_are_listed_per_repo(cfg):
    path = reckn_paths(cfg)[0]
    gh = FakeGh(prs={path: [{"number": 640, "title": "fix fees", "head": "RECKN-3588-x",
                             "base": "dev", "url": "https://github.com/o/r/pull/640", "draft": False}]})
    text = cb.build_brief("reckn", cfg, make_sources(odoo=FakeOdoo(), gh=gh), NOW - timedelta(days=1), NOW)
    assert "#640" in text and "RECKN-3588-x -> dev" in text


def test_missing_gh_degrades_once(cfg):
    gh = FakeGh(error="gh not installed")
    text = cb.build_brief("reckn", cfg, make_sources(odoo=FakeOdoo(), gh=gh), NOW - timedelta(days=1), NOW)
    assert text.count("> source gh unavailable: gh not installed") == 1


def test_fathom_meetings_are_titles_and_ids_only_per_account(cfg):
    fathom = FakeFathom(meetings={"appxcale": [{"id": "123", "title": "Reck'N weekly",
                                                "started_at": "2026-11-11T20:00:00Z",
                                                "transcript": "SECRET TRANSCRIPT"}]},
                        fail_accounts={"camilo"})
    text = cb.build_brief("reckn", cfg, make_sources(odoo=FakeOdoo(), fathom=fathom), NOW - timedelta(days=1), NOW)
    assert "Reck'N weekly" in text and "123" in text
    assert "SECRET TRANSCRIPT" not in text
    assert "> source fathom:camilo unavailable: bad key" in text


def test_fathom_credential_failure_degrades(cfg):
    sources = make_sources(odoo=FakeOdoo())
    sources.fathom = boom
    text = cb.build_brief("reckn", cfg, sources, NOW - timedelta(days=1), NOW)
    assert "> source fathom unavailable: Missing .env" in text


def test_brief_stays_compact(cfg):
    cards = [{"id": i, "name": "x" * 60, "stage": s}
             for i, s in enumerate(["Intake", "Backlog", "To do", "Current Sprint", "In Progress"] * 20)]
    commits = {p: [{"sha": f"{i:07x}", "date": "2026-11-11T09:00:00-05:00", "subject": "y" * 60}
                   for i in range(50)] for p in reckn_paths(cfg)}
    text = cb.build_brief("reckn", cfg, make_sources(odoo=FakeOdoo(cards=cards), git=FakeGit(commits=commits)),
                          NOW - timedelta(days=1), NOW)
    assert len(text) < 16000  # ~3-4k tokens worst case


# ----------------------------------------------------------------- CLI

def test_main_writes_the_dated_brief_into_state(tmp_path, cfg):
    sources = make_sources(odoo=FakeOdoo())
    rc = cb.main(["--project", "reckn", "--state-dir", str(tmp_path)], sources=sources, now=NOW)
    out = tmp_path / "reckn" / "brief-2026-11-12.md"
    assert rc == 0
    assert out.exists()
    assert "generated_at:" in out.read_text(encoding="utf-8")


def test_main_all_writes_one_brief_per_project(tmp_path):
    sources = make_sources(odoo=FakeOdoo())
    cb.main(["--project", "all", "--state-dir", str(tmp_path)], sources=sources, now=NOW)
    for key in ("reckn", "nomina", "buyer"):
        assert (tmp_path / key / "brief-2026-11-12.md").exists()


def test_main_out_overrides_the_file_for_one_project(tmp_path):
    out = tmp_path / "custom.md"
    cb.main(["--project", "nomina", "--out", str(out), "--state-dir", str(tmp_path)],
            sources=make_sources(odoo=FakeOdoo(project_name="Mi Nomina")), now=NOW)
    assert "project: nomina" in out.read_text(encoding="utf-8")


def test_main_rejects_an_unknown_project(tmp_path):
    with pytest.raises(SystemExit):
        cb.main(["--project", "plus1", "--state-dir", str(tmp_path)], sources=make_sources(), now=NOW)


def test_wiki_root_prefers_env(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_WIKI", str(tmp_path))
    assert cb.wiki_root({"wiki_root_default": "C:/nowhere"}) == tmp_path
    monkeypatch.delenv("LLM_WIKI")
    assert cb.wiki_root({"wiki_root_default": "C:/nowhere"}) == Path("C:/nowhere")
