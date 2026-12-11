"""The task-prompt templates must render prompts that run_card.py accepts with no hand edits."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path, PureWindowsPath

import pytest

import run_card as rc

ASSETS = Path(__file__).resolve().parents[2] / "skills" / "task-prompt" / "assets"

PREFIX = "RECKN"
SINGLE_ID, SINGLE_SLUG = "9101", "venue-badge"
PAIR_ID, PAIR_SLUG = "9102", "invite-statuses"
SINGLE_REPOS = ["customer-expo"]
PAIR_REPOS = ["reckn-backend", "customer-expo"]
E2E_STEPS = "1. Sign in as the organizer.\n2. Open the invite sheet and see one check per invitee."


# ----------------------------------------------------------------- helpers

def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        capture_output=True,
        check=True,
    )
    return proc.stdout.strip()


def _commit(repo: Path, path: str, subject: str) -> str:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"{subject}\n", encoding="utf-8")
    _git(repo, "add", path)
    _git(repo, "commit", "-m", subject)
    return _git(repo, "rev-parse", "HEAD")


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")
    _commit(repo, "README.md", "chore: initial commit")
    return repo


def _render(parts: list[str], values: dict[str, str], targets: list[str], known: list[str]) -> str:
    """Do what task-prompt does: concatenate the assets, drop the authoring comments, keep only
    the target repos' table rows, and fill the card placeholders. Prose placeholders stay."""
    text = "\n\n".join((ASSETS / p).read_text(encoding="utf-8") for p in parts)
    text = re.sub(r"<!--.*?-->\n?", "", text, flags=re.DOTALL)
    others = [r for r in known if r not in targets]
    kept = [
        line for line in text.splitlines()
        if not (line.lstrip().startswith("|") and any(f"`{r}`" in line for r in others))
    ]
    text = "\n".join(kept) + "\n"
    for key, val in values.items():
        text = text.replace(f"<{key}>", val)
    return text


def _values(card_id: str, slug: str, nn: str, repos: list[str], batch: Path, cfg: dict) -> dict[str, str]:
    return {
        "PREFIX": PREFIX,
        "id": card_id,
        "slug": slug,
        "NN": nn,
        "total": "2",
        "integration": "dev",
        "pr_target": "dev",
        "batch_dir": str(PureWindowsPath(batch)),
        "worktrees_root": str(PureWindowsPath(cfg["worktrees_root"])),
        "target repo shas": ", ".join(f"{r} <sha>" for r in repos),
        "target repos": ", ".join(repos),
    }


@pytest.fixture
def batch(tmp_path):
    """A rendered reckn batch: one single and one planner/builder pair, no decision records yet."""
    cfg = dict(rc.load_config())
    prompts_root = tmp_path / "prompts"
    batch_dir = prompts_root / "reckn-2026-12-01"
    (batch_dir / "decisions").mkdir(parents=True)
    cfg["prompts_root"] = str(prompts_root)
    known = [r["name"] for r in cfg["projects"]["reckn"]["repos"]]

    single_vals = _values(SINGLE_ID, SINGLE_SLUG, "01", SINGLE_REPOS, batch_dir, cfg)
    pair_vals = _values(PAIR_ID, PAIR_SLUG, "02", PAIR_REPOS, batch_dir, cfg)
    head = ["context-reckn.md", "rules-block.md"]
    files = {
        "single": (batch_dir / f"01-{SINGLE_ID}-{SINGLE_SLUG}.md", head + ["single.md"], single_vals, SINGLE_REPOS),
        "planner": (batch_dir / f"02-{PAIR_ID}-{PAIR_SLUG}-planner.md", head + ["planner.md"], pair_vals, PAIR_REPOS),
        "builder": (batch_dir / f"02-{PAIR_ID}-{PAIR_SLUG}-builder.md", head + ["builder.md"], pair_vals, PAIR_REPOS),
    }
    texts = {}
    for role, (path, parts, vals, repos) in files.items():
        texts[role] = _render(parts, vals, repos, known)
        path.write_text(texts[role], encoding="utf-8")
    return {"cfg": cfg, "root": prompts_root, "dir": batch_dir, "known": known, "texts": texts,
            "paths": {role: f[0] for role, f in files.items()}}


def _decision_from_planner(planner_text: str) -> str:
    m = re.search(r"### decisions/\d+\.md outline\s*```\n(.*?)```", planner_text, re.DOTALL)
    assert m, "planner template lost its decision outline"
    # The planner fills the outline; the E2E steps go right under their heading.
    return m.group(1).replace("## E2E scenario\n", f"## E2E scenario\n\n{E2E_STEPS}\n\n")


def _decision_from_rules(prompt_text: str) -> str:
    branch = re.search(r"^\s*(Branch: .+)$", prompt_text, re.MULTILINE)
    base = re.search(r"^\s*(Base: .+)$", prompt_text, re.MULTILINE)
    assert branch and base, "rules block lost the Branch/Base lines"
    return f"{branch.group(1)}\n{base.group(1)}\n# decision\n## E2E scenario\n\n{E2E_STEPS}\n"


# ----------------------------------------------------------------- prompts

def test_prompts_have_one_repositories_table_with_exactly_the_target_repos(batch):
    project_cfg = batch["cfg"]["projects"]["reckn"]
    for role, expected in (("single", SINGLE_REPOS), ("planner", PAIR_REPOS), ("builder", PAIR_REPOS)):
        text = batch["texts"][role]
        assert "<!--" not in text
        assert [r["name"] for r in rc.resolve_target_repos(project_cfg, prompt_text=text)] == expected
        assert text.count("| Repo | Integration / PR target |") == 1


def test_find_card_prompt_picks_single_planner_and_builder(batch):
    root, paths = batch["root"], batch["paths"]
    assert rc.find_card_prompt(root, PAIR_ID, role="planner") == (batch["dir"], paths["planner"])
    assert rc.find_card_prompt(root, PAIR_ID, role="builder") == (batch["dir"], paths["builder"])
    assert rc.find_card_prompt(root, SINGLE_ID, role="builder") == (batch["dir"], paths["single"])


def test_branch_and_repos_come_from_the_file_name_and_table_before_a_decision(batch):
    for card_id, slug, role, repos in (
        (SINGLE_ID, SINGLE_SLUG, "builder", SINGLE_REPOS),
        (PAIR_ID, PAIR_SLUG, "planner", PAIR_REPOS),
    ):
        project, _, _, _, decision, branch, targets = rc.resolve_card_branch_and_repos(
            batch["cfg"], card_id, role=role
        )
        assert project == "reckn"
        assert decision is None
        assert branch == f"{PREFIX}-{card_id}-{slug}"
        assert [r["name"] for r in targets] == repos
        # The rules block names that exact branch, and run-card's worktree for it.
        prompt = batch["texts"]["single" if card_id == SINGLE_ID else "planner"]
        assert f"Branch `{branch}` in every target repo ({', '.join(repos)})" in prompt
        wt = PureWindowsPath(batch["cfg"]["worktrees_root"]) / branch / "<repo>"
        assert str(wt) in prompt


@pytest.mark.parametrize("source", ["planner", "single"])
def test_decision_record_parses_branch_repos_base_and_e2e(batch, source):
    if source == "planner":
        card_id, slug, repos = PAIR_ID, PAIR_SLUG, PAIR_REPOS
        decision_text = _decision_from_planner(batch["texts"]["planner"])
    else:
        card_id, slug, repos = SINGLE_ID, SINGLE_SLUG, SINGLE_REPOS
        decision_text = _decision_from_rules(batch["texts"]["single"])
    branch = f"{PREFIX}-{card_id}-{slug}"
    decision_path = batch["dir"] / "decisions" / f"{card_id}.md"
    decision_path.write_text(decision_text, encoding="utf-8")

    parsed = rc.parse_decision_file(decision_path, known_repos=batch["known"])
    assert parsed["branch"] == branch
    assert parsed["repos"] == repos

    base = rc.BASE_LINE_RE.search(decision_text)
    assert base, "Base: must sit on its own line"
    assert base.group(1) == "origin/dev @ " + ", ".join(f"{r} <sha>" for r in repos)
    assert "Base:" not in rc.BRANCH_LINE_RE.search(decision_text).group(2)

    assert rc.extract_e2e_scenario(decision_path) == E2E_STEPS

    _, _, _, _, decision, resolved_branch, targets = rc.resolve_card_branch_and_repos(
        batch["cfg"], card_id, role="builder"
    )
    assert decision is not None
    assert resolved_branch == branch
    assert [r["name"] for r in targets] == repos


# ----------------------------------------------------------------- RED commit

def _red_subject_examples() -> list[str]:
    examples: set[str] = set()
    for name in ("rules-block.md", "planner.md", "single.md"):
        text = (ASSETS / name).read_text(encoding="utf-8")
        found = re.findall(r"`(test\(<scope>\):[^`]*)`", text)
        assert found, f"{name} has no RED commit subject example"
        examples.update(found)
    return sorted(examples)


@pytest.mark.parametrize("template", _red_subject_examples())
def test_red_subject_example_is_found_by_the_gate(tmp_path, template):
    subject = (
        template.replace("<scope>", "events")
        .replace("<what it pins>", "pin invitation statuses")
        .replace("<PREFIX>", PREFIX)
        .replace("<id>", PAIR_ID)
    )
    assert "<" not in subject, f"unfilled placeholder in {template!r}"
    repo = _init_repo(tmp_path)
    _commit(repo, "tests/test_old.py", "test: older suite already on dev")
    red = _commit(repo, "tests/test_invite_9102.py", subject)
    # A newer untagged test commit is only the fallback; the tagged subject must win on its own.
    _commit(repo, "tests/test_other.py", "test(other): unrelated suite")
    _commit(repo, "apps/invite.py", f"feat(events): invitation statuses ({PREFIX}-{PAIR_ID})")

    assert rc.find_red_commit(repo, PAIR_ID, branch_prefix=PREFIX) == red

    result = rc.check_worktree_gate("reckn-backend", repo, PAIR_ID, branch_prefix=PREFIX)
    assert result.red_sha == red
    assert result.commits_after_red == 2
    assert result.passed, result.errors


def test_a_later_tagged_test_commit_would_replace_the_red_commit(tmp_path):
    """Why edge-case tests go in feat/fix commits: the gate takes the newest tagged test commit."""
    repo = _init_repo(tmp_path)
    _commit(repo, "tests/test_invite.py", f"test(events): pin statuses ({PREFIX}-{PAIR_ID})")
    later = _commit(repo, "tests/test_edge.py", f"test(events): edge case ({PREFIX}-{PAIR_ID})")
    assert rc.find_red_commit(repo, PAIR_ID, branch_prefix=PREFIX) == later


# ----------------------------------------------------------------- runtime notes

def test_single_template_says_to_run_with_go_not_headless_build():
    single = (ASSETS / "single.md").read_text(encoding="utf-8")
    assert "run-card go <id>" in single
    assert "--headless" in single


def test_reckn_dashboard_build_is_not_npm_run_build():
    context = (ASSETS / "context-reckn.md").read_text(encoding="utf-8")
    row = next(line for line in context.splitlines() if line.startswith("| `dashboard`"))
    assert "npx react-app-rewired build" in row


def test_templates_target_mac_ios_simulator_not_android_emulator():
    rules = (ASSETS / "rules-block.md").read_text(encoding="utf-8")
    planner = (ASSETS / "planner.md").read_text(encoding="utf-8")
    builder = (ASSETS / "builder.md").read_text(encoding="utf-8")
    assert "Mac iOS Simulator" in rules
    assert "qa-accounts.local.md" in rules
    assert "Mac iOS Simulator" in planner
    assert "run-card e2e <id>" in builder
    assert "ask_followers()" in rules
    assert "DRF/JWT session tokens" in rules
    assert "FOLLOW-UPS" in rules
    assert "COP (Wompi sandbox)" in planner
    assert "EN ↔ ES" in planner
