#!/usr/bin/env python3
"""Minimal card runner for planner/builder prompts, worktrees, quality gates, and iOS sync.

Subcommands:
    plan  <card_id>   Prepare worktree(s) and launch interactive planner runtime.
    build <card_id>   Run builder runtime, enforce RED-test quality gate, write report, open Draft PR.
    check <card_id>   Run the quality gate read-only against existing worktree(s).
    ios   <card_id>   Sync branch on the Mac builder over SSH and run minimal iOS action.
    clean <card_id>   Remove card worktree(s) and prune affected repositories.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import yaml

HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = HERE / "projects.yaml"

PROJECT_PREFIXES: tuple[tuple[str, str], ...] = (
    ("reckn-", "reckn"),
    ("mi-nomina-", "nomina"),
    ("nomina-", "nomina"),
    ("buyer-", "buyer"),
)

DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
BRANCH_LINE_RE = re.compile(r"(?im)^Branch:\s*`?([A-Za-z0-9._/-]+)`?(.*)$")
BASE_LINE_RE = re.compile(r"(?im)^Base:\s*(.*)$")


class CardError(RuntimeError):
    """User-facing operational error."""


@dataclass
class RepoGateResult:
    repo_name: str
    worktree: Path
    passed: bool
    red_sha: str | None = None
    commits_after_red: int = 0
    dirty_files: list[str] = field(default_factory=list)
    modified_red_files: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    commit_log: str = ""
    diffstat: str = ""


# ----------------------------------------------------------------- config & discovery

def load_config(path: Path | str = DEFAULT_CONFIG) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def infer_project(batch_name: str, explicit: str | None = None) -> str:
    if explicit:
        return explicit
    lower = batch_name.lower()
    for prefix, proj in PROJECT_PREFIXES:
        if lower.startswith(prefix):
            return proj
    raise CardError(f"Cannot infer project from batch folder '{batch_name}'; pass --project.")


def _batch_sort_key(batch_dir: Path, prompt_path: Path) -> tuple[str, float, str]:
    m = DATE_RE.search(batch_dir.name)
    date_part = m.group(1) if m else ""
    try:
        mtime = prompt_path.stat().st_mtime
    except OSError:
        mtime = 0.0
    return (date_part, mtime, batch_dir.name)


def find_card_prompt(
    prompts_root: Path,
    card_id: str,
    role: str = "any",
    project: str | None = None,
) -> tuple[Path, Path]:
    """Find the newest matching prompt for card_id under prompts_root.

    role: 'planner', 'builder', or 'any'.
    Returns (batch_dir, prompt_path).
    """
    if not prompts_root.exists():
        raise CardError(f"prompts_root does not exist: {prompts_root}")

    candidates: list[tuple[tuple[str, float, str], Path, Path]] = []
    token = f"-{card_id}-"

    for batch_dir in prompts_root.iterdir():
        if not batch_dir.is_dir():
            continue
        if project:
            try:
                inferred = infer_project(batch_dir.name)
            except CardError:
                continue
            if inferred != project:
                continue

        role_matches: list[Path] = []
        fallback_matches: list[Path] = []
        for p in batch_dir.iterdir():
            if not p.is_file() or p.suffix != ".md":
                continue
            if token not in p.name:
                continue
            name = p.name
            if role == "planner":
                if name.endswith("-planner.md"):
                    role_matches.append(p)
                elif not name.endswith("-builder.md"):
                    fallback_matches.append(p)
            elif role == "builder":
                if name.endswith("-builder.md"):
                    role_matches.append(p)
                elif not name.endswith("-planner.md"):
                    fallback_matches.append(p)
            else:
                role_matches.append(p)

        chosen = role_matches or fallback_matches
        for p in chosen:
            candidates.append((_batch_sort_key(batch_dir, p), batch_dir, p))

    if not candidates:
        raise CardError(f"No {role} prompt found for card {card_id} under {prompts_root}")

    candidates.sort(key=lambda item: item[0], reverse=True)
    _, best_batch, best_prompt = candidates[0]
    return best_batch, best_prompt


def parse_decision_file(path: Path, known_repos: list[str] | None = None) -> dict[str, Any]:
    """Parse Branch and referenced repos from decisions/<id>.md."""
    text = path.read_text(encoding="utf-8")
    result: dict[str, Any] = {"branch": None, "repos": []}

    branch_match = BRANCH_LINE_RE.search(text)
    branch_tail = ""
    if branch_match:
        result["branch"] = branch_match.group(1).strip()
        branch_tail = branch_match.group(2)

    base_match = BASE_LINE_RE.search(text)
    base_tail = base_match.group(1) if base_match else ""

    if known_repos:
        # Strip negated clauses like "; no reckn-host-app branch" before matching repo names.
        positive_branch = re.split(r"(?i)(?:;|,\s*)\s*no\b", branch_tail, maxsplit=1)[0]
        header_text = f"{positive_branch}\n{base_tail}"
        found: list[str] = []
        for repo in known_repos:
            if re.search(rf"(?<![A-Za-z0-9_-]){re.escape(repo)}(?![A-Za-z0-9_-])", header_text):
                found.append(repo)
        result["repos"] = found

    return result


def derive_slug_from_prompt(prompt_path: Path, card_id: str) -> str:
    stem = prompt_path.stem
    for suffix in ("-planner", "-builder"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    marker = f"-{card_id}-"
    if marker in stem:
        return stem.split(marker, 1)[1]
    if stem.startswith(f"{card_id}-"):
        return stem[len(card_id) + 1 :]
    return stem


def derive_branch(
    project_cfg: dict[str, Any],
    card_id: str,
    prompt_path: Path,
    decision: dict[str, Any] | None = None,
) -> str:
    if decision and decision.get("branch"):
        return str(decision["branch"])
    slug = derive_slug_from_prompt(prompt_path, card_id)
    prefix = (project_cfg.get("branch_prefix") or "").strip()
    return f"{prefix}-{card_id}-{slug}" if prefix else f"{card_id}-{slug}"


def resolve_target_repos(
    project_cfg: dict[str, Any],
    explicit_repos: str | None = None,
    decision: dict[str, Any] | None = None,
    prompt_text: str = "",
) -> list[dict[str, Any]]:
    repos_by_name = {r["name"]: r for r in project_cfg["repos"]}
    all_names = list(repos_by_name.keys())

    if explicit_repos:
        names = [n.strip() for n in explicit_repos.split(",") if n.strip()]
        unknown = [n for n in names if n not in repos_by_name]
        if unknown:
            raise CardError(f"Unknown repo(s): {', '.join(unknown)}. Valid: {', '.join(all_names)}")
        return [repos_by_name[n] for n in names]

    if decision and decision.get("repos"):
        matched = [repos_by_name[n] for n in decision["repos"] if n in repos_by_name]
        if matched:
            return matched

    # Prefer the prompt's Repositories markdown table over full-text scan to avoid boilerplate noise.
    table_repos: list[str] = []
    for line in prompt_text.splitlines():
        if line.lstrip().startswith("|"):
            for name in all_names:
                if f"`{name}`" in line and name not in table_repos:
                    table_repos.append(name)
    if table_repos:
        return [repos_by_name[n] for n in table_repos]

    mentioned = [
        name for name in all_names
        if re.search(rf"(?<![A-Za-z0-9_-]){re.escape(name)}(?![A-Za-z0-9_-])", prompt_text)
    ]
    if mentioned:
        return [repos_by_name[n] for n in mentioned]

    return [project_cfg["repos"][0]]


def resolve_card_branch_and_repos(
    cfg: dict[str, Any],
    card_id: str,
    role: str = "any",
    project_arg: str | None = None,
    repos_arg: str | None = None,
) -> tuple[str, dict[str, Any], Path, Path, dict[str, Any] | None, str, list[dict[str, Any]]]:
    prompts_root = Path(cfg["prompts_root"])
    batch_dir, prompt_path = find_card_prompt(prompts_root, card_id, role=role, project=project_arg)
    project_key = infer_project(batch_dir.name, explicit=project_arg)
    if project_key not in cfg["projects"]:
        raise CardError(f"Unknown project '{project_key}'")
    project_cfg = cfg["projects"][project_key]
    known_repos = [r["name"] for r in project_cfg["repos"]]

    decision_path = batch_dir / "decisions" / f"{card_id}.md"
    decision = parse_decision_file(decision_path, known_repos=known_repos) if decision_path.exists() else None
    branch = derive_branch(project_cfg, card_id, prompt_path, decision=decision)
    prompt_text = prompt_path.read_text(encoding="utf-8")
    target_repos = resolve_target_repos(
        project_cfg, explicit_repos=repos_arg, decision=decision, prompt_text=prompt_text
    )
    return project_key, project_cfg, batch_dir, prompt_path, decision, branch, target_repos


# ----------------------------------------------------------------- git & worktrees

def _run(
    cmd: list[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    check: bool = True,
    capture: bool = True,
) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=merged_env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=capture,
        check=check,
    )


def _git(repo_path: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return _run(["git", "-C", str(repo_path), *args], check=check)


def worktree_path(cfg: dict[str, Any], branch: str, repo_name: str) -> Path:
    return Path(cfg["worktrees_root"]) / branch / repo_name


def _link_dir_junction(src: Path, dst: Path) -> None:
    """Create a directory junction on Windows (or symlink elsewhere) without copying data."""
    if os.name == "nt":
        _run(["cmd", "/c", "mklink", "/J", str(dst), str(src)], check=True)
    else:
        dst.symlink_to(src, target_is_directory=True)


def hydrate_worktree(repo_path: Path, wt_path: Path) -> list[str]:
    """Copy local .env files and link local Python venvs from main checkout into a new worktree."""
    hydrated: list[str] = []
    for rel_env in (".env", "backend-django/.env", "frontend-web/.env"):
        src = repo_path / rel_env
        dst = wt_path / rel_env
        if src.is_file() and (not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            hydrated.append(rel_env)

    for rel_venv in ("env", "venv", "backend-django/venv"):
        src = repo_path / rel_venv
        dst = wt_path / rel_venv
        if src.is_dir() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            _link_dir_junction(src, dst)
            hydrated.append(f"{rel_venv} (junction)")
    return hydrated


def ensure_worktree(
    repo_cfg: dict[str, Any],
    branch: str,
    wt_path: Path,
    dry_run: bool = False,
) -> Path:
    repo_path = Path(repo_cfg["path"])
    integration = repo_cfg["integration_branch"]

    if wt_path.exists() and (wt_path / ".git").exists():
        hydrated = hydrate_worktree(repo_path, wt_path) if not dry_run else []
        extra = f" (hydrated: {', '.join(hydrated)})" if hydrated else ""
        print(f"[worktree] reuse {wt_path}{extra}")
        return wt_path

    # Git forbids checking out the same branch in two worktrees; reuse main checkout if already on it.
    if repo_path.exists():
        cur = _git(repo_path, "branch", "--show-current", check=False)
        if cur.returncode == 0 and cur.stdout.strip() == branch:
            print(f"[worktree] branch {branch} is already checked out at {repo_path}; reusing it")
            return repo_path

    if dry_run:
        print(f"[dry-run] git -C {repo_path} fetch origin {integration}")
        print(f"[dry-run] git -C {repo_path} worktree add -b {branch} {wt_path} origin/{integration}")
        return wt_path

    wt_path.parent.mkdir(parents=True, exist_ok=True)
    _git(repo_path, "fetch", "origin", integration)

    local_ref = _git(repo_path, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False)
    remote_ref = _git(repo_path, "show-ref", "--verify", "--quiet", f"refs/remotes/origin/{branch}", check=False)

    if local_ref.returncode == 0:
        _git(repo_path, "worktree", "add", str(wt_path), branch)
    elif remote_ref.returncode == 0:
        _git(repo_path, "worktree", "add", "-b", branch, str(wt_path), f"origin/{branch}")
    else:
        _git(repo_path, "worktree", "add", "-b", branch, str(wt_path), f"origin/{integration}")

    hydrated = hydrate_worktree(repo_path, wt_path)
    extra = f" (hydrated: {', '.join(hydrated)})" if hydrated else ""
    print(f"[worktree] created {wt_path} on {branch}{extra}")
    return wt_path


# ----------------------------------------------------------------- runtime command builder

def build_runtime_command(
    runtime_name: str,
    runtime_cfg: dict[str, Any],
    prompt_file: Path,
    primary_dir: Path,
    extra_dirs: list[Path],
    interactive: bool,
    resume_note: str | None = None,
    use_herdr: bool = False,
    herdr_available: bool | None = None,
    model: str | None = None,
    effort: str | None = None,
) -> tuple[list[str], dict[str, str]]:
    """Build (argv, env_overrides) for a configured runtime."""
    cmd = str(runtime_cfg.get("cmd") or runtime_name)
    raw_env = runtime_cfg.get("env") or {}
    env_overrides = {k: os.path.expanduser(str(v)) for k, v in raw_env.items()}

    prompt_arg = f"Read and follow all instructions in {prompt_file}."
    if resume_note:
        prompt_arg = f"{prompt_arg}\n\n{resume_note}"

    add_dir_args: list[str] = []
    for d in extra_dirs:
        add_dir_args.extend(["--add-dir", str(d)])

    model_args: list[str] = ["--model", model] if model else []
    effort_args: list[str] = ["--effort", effort] if effort else []

    if runtime_name == "agy" or cmd == "agy":
        if interactive:
            argv = [cmd, *model_args, *effort_args, *add_dir_args, "-i", prompt_arg]
        else:
            argv = [cmd, "--dangerously-skip-permissions", *model_args, *effort_args, *add_dir_args, "-p", prompt_arg]
    elif runtime_name == "opencode" or cmd == "opencode":
        if interactive:
            argv = [cmd, str(primary_dir)]
        else:
            argv = [cmd, "run", *model_args, "--file", str(prompt_file), "--auto"]
            if resume_note:
                argv.append(resume_note)
    elif runtime_name in ("claude-max", "claude-pro") or cmd == "claude":
        sep = ["--"] if add_dir_args else []
        if interactive:
            argv = [cmd, *model_args, *effort_args, *add_dir_args, *sep, prompt_arg]
        else:
            argv = [cmd, "-p", "--permission-mode", "auto", *model_args, *effort_args, *add_dir_args, *sep, prompt_arg]
    else:
        raise CardError(f"Unsupported runtime: {runtime_name}")

    if use_herdr:
        has_herdr = herdr_available if herdr_available is not None else (shutil.which("herdr") is not None)
        if has_herdr:
            argv = ["herdr", *argv]

    return argv, env_overrides


# ----------------------------------------------------------------- quality gate

def find_red_commit(repo_path: Path, card_id: str, branch_prefix: str = "") -> str | None:
    """Locate the latest planner RED test commit on HEAD."""
    proc = _git(repo_path, "log", "--format=%H\x1f%s", "-n", "100", check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        return None

    card_tag = f"{branch_prefix}-{card_id}" if branch_prefix else card_id
    strict_re = re.compile(
        rf"^test(?:\([^)]*\))?:.*\(\s*(?:{re.escape(card_tag)}|{re.escape(card_id)})\s*\)",
        re.IGNORECASE,
    )
    fallback_sha: str | None = None

    for line in proc.stdout.splitlines():
        if "\x1f" not in line:
            continue
        sha, subject = line.split("\x1f", 1)
        if strict_re.search(subject):
            return sha
        if fallback_sha is None and re.match(r"^test(?:\([^)]*\))?:", subject, re.IGNORECASE):
            fallback_sha = sha

    return fallback_sha


def check_worktree_gate(
    repo_name: str,
    wt_path: Path,
    card_id: str,
    branch_prefix: str = "",
) -> RepoGateResult:
    """Run all 3 quality gate checks against a single worktree."""
    errors: list[str] = []
    if not wt_path.exists():
        return RepoGateResult(
            repo_name=repo_name,
            worktree=wt_path,
            passed=False,
            errors=[f"Worktree does not exist: {wt_path}"],
        )

    status_proc = _git(wt_path, "status", "--porcelain", check=False)
    dirty_files = [line.strip() for line in status_proc.stdout.splitlines() if line.strip()]
    if dirty_files:
        errors.append(f"Working tree is dirty ({len(dirty_files)} item(s))")

    red_sha = find_red_commit(wt_path, card_id=card_id, branch_prefix=branch_prefix)
    if not red_sha:
        errors.append("No RED test commit found on branch")
        return RepoGateResult(
            repo_name=repo_name,
            worktree=wt_path,
            passed=False,
            dirty_files=dirty_files,
            errors=errors,
        )

    count_proc = _git(wt_path, "rev-list", "--count", f"{red_sha}..HEAD", check=False)
    commits_after = int(count_proc.stdout.strip() or "0") if count_proc.returncode == 0 else 0
    if commits_after < 1:
        errors.append(f"No new commits after RED commit {red_sha[:8]}")

    red_files_proc = _git(
        wt_path, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", red_sha, check=False
    )
    red_files = [f.strip() for f in red_files_proc.stdout.splitlines() if f.strip()]

    modified_red_files: list[str] = []
    if red_files and commits_after >= 1:
        mod_proc = _git(wt_path, "diff", "--name-only", f"{red_sha}..HEAD", "--", *red_files, check=False)
        modified_red_files = [f.strip() for f in mod_proc.stdout.splitlines() if f.strip()]
        if modified_red_files:
            errors.append(f"RED test file(s) modified after RED commit: {', '.join(modified_red_files)}")

    log_proc = _git(wt_path, "log", "--oneline", f"{red_sha}..HEAD", check=False)
    stat_proc = _git(wt_path, "diff", "--stat", f"{red_sha}..HEAD", check=False)

    return RepoGateResult(
        repo_name=repo_name,
        worktree=wt_path,
        passed=not errors,
        red_sha=red_sha,
        commits_after_red=commits_after,
        dirty_files=dirty_files,
        modified_red_files=modified_red_files,
        errors=errors,
        commit_log=log_proc.stdout.strip(),
        diffstat=stat_proc.stdout.strip(),
    )


def has_wip_in_worktrees(worktrees: list[tuple[dict[str, Any], Path]], card_id: str, branch_prefix: str) -> bool:
    for _, wt in worktrees:
        if not wt.exists():
            continue
        if _git(wt, "status", "--porcelain", check=False).stdout.strip():
            return True
        red_sha = find_red_commit(wt, card_id=card_id, branch_prefix=branch_prefix)
        if red_sha:
            cnt = _git(wt, "rev-list", "--count", f"{red_sha}..HEAD", check=False).stdout.strip()
            if cnt.isdigit() and int(cnt) > 0:
                return True
    return False


def write_report(
    batch_dir: Path,
    card_id: str,
    branch: str,
    runtime: str,
    results: list[RepoGateResult],
    builder_output: str,
) -> Path:
    reports_dir = batch_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"{card_id}.md"

    overall = "PASS" if all(r.passed for r in results) else "FAIL"
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [
        f"# Card {card_id} Build Report",
        "",
        f"- **Status:** {overall}",
        f"- **Branch:** `{branch}`",
        f"- **Runtime:** `{runtime}`",
        f"- **Generated:** {now_iso}",
        "",
        "## Quality Gate",
        "",
    ]

    for r in results:
        state = "PASS" if r.passed else "FAIL"
        lines.append(f"### {r.repo_name} — {state}")
        lines.append(f"- Worktree: `{r.worktree}`")
        lines.append(f"- RED commit: `{r.red_sha[:8] if r.red_sha else 'none'}`")
        lines.append(f"- Commits after RED: {r.commits_after_red}")
        lines.append(f"- Working tree clean: {'yes' if not r.dirty_files else 'no'}")
        lines.append(f"- RED files untouched: {'yes' if not r.modified_red_files else 'no'}")
        if r.errors:
            lines.append("- Errors:")
            for err in r.errors:
                lines.append(f"  - {err}")
        if r.commit_log:
            lines.extend(["", "#### Commits", "```", r.commit_log, "```"])
        if r.diffstat:
            lines.extend(["", "#### Diffstat", "```", r.diffstat, "```"])
        lines.append("")

    lines.extend([
        "## Builder Output",
        "",
        "```",
        builder_output.strip() or "(no output captured)",
        "```",
        "",
    ])
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


# ----------------------------------------------------------------- iOS classifier

def classify_ios_changes(changed_files: list[str], force_native: bool = False) -> str:
    """Classify iOS build action from git diff --name-only paths."""
    if force_native:
        return "native"

    normalized = [f.strip().replace("\\", "/").lstrip("./") for f in changed_files if f.strip()]
    for f in normalized:
        if (
            f == "app.json"
            or f.startswith("app.config.")
            or f == "eas.json"
            or f.startswith("ios/")
            or f.startswith("plugins/")
        ):
            return "native"

    for f in normalized:
        if f in ("package.json", "pnpm-lock.yaml"):
            return "install"

    return "reload"


# ----------------------------------------------------------------- subcommands

def cmd_plan(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    _, project_cfg, _, prompt_path, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="planner", project_arg=args.project, repos_arg=args.repos
    )
    runtime_name = args.runtime
    if runtime_name not in cfg.get("runtimes", {}):
        raise CardError(f"Unknown runtime '{runtime_name}'")

    wts = [
        ensure_worktree(repo_cfg, branch, worktree_path(cfg, branch, repo_cfg["name"]), dry_run=args.dry_run)
        for repo_cfg in target_repos
    ]
    primary_dir, extra_dirs = wts[0], wts[1:]
    argv, env_overrides = build_runtime_command(
        runtime_name=runtime_name,
        runtime_cfg=cfg["runtimes"][runtime_name],
        prompt_file=prompt_path,
        primary_dir=primary_dir,
        extra_dirs=extra_dirs,
        interactive=True,
        use_herdr=args.herdr,
        model=args.model,
        effort=args.effort,
    )

    print(f"[plan] card={args.card_id} branch={branch} prompt={prompt_path}")
    print(f"[plan] cwd={primary_dir} cmd={' '.join(shlex.quote(a) for a in argv)}")
    if env_overrides:
        print(f"[plan] env={env_overrides}")
    if args.dry_run:
        return 0

    proc = _run(argv, cwd=primary_dir, env=env_overrides, check=False, capture=False)
    return proc.returncode


def cmd_build(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    project_key, project_cfg, batch_dir, prompt_path, decision, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="builder", project_arg=args.project
    )
    decision_path = batch_dir / "decisions" / f"{args.card_id}.md"
    if prompt_path.name.endswith("-builder.md") and not decision_path.exists():
        raise CardError(f"Missing decision record: {decision_path}. Run planner first.")

    runtime_name = args.runtime
    if runtime_name not in cfg.get("runtimes", {}):
        raise CardError(f"Unknown runtime '{runtime_name}'")

    repo_wts = [
        (repo_cfg, ensure_worktree(repo_cfg, branch, worktree_path(cfg, branch, repo_cfg["name"]), dry_run=args.dry_run))
        for repo_cfg in target_repos
    ]
    primary_dir = repo_wts[0][1]
    extra_dirs = [wt for _, wt in repo_wts[1:]]

    branch_prefix = (project_cfg.get("branch_prefix") or "").strip()
    resume_note = None
    if not args.dry_run and has_wip_in_worktrees(repo_wts, args.card_id, branch_prefix):
        resume_note = (
            "Resume note: this worktree already has commits after the RED commit or uncommitted changes. "
            "Inspect `git log` and `git status` first, and continue from where the previous runtime stopped."
        )

    argv, env_overrides = build_runtime_command(
        runtime_name=runtime_name,
        runtime_cfg=cfg["runtimes"][runtime_name],
        prompt_file=prompt_path,
        primary_dir=primary_dir,
        extra_dirs=extra_dirs,
        interactive=args.interactive,
        resume_note=resume_note,
        model=args.model,
        effort=args.effort,
    )

    print(f"[build] card={args.card_id} branch={branch} prompt={prompt_path}")
    print(f"[build] cwd={primary_dir} cmd={' '.join(shlex.quote(a) for a in argv)}")
    if env_overrides:
        print(f"[build] env={env_overrides}")
    if args.dry_run:
        return 0

    captured = ""
    if args.interactive:
        proc = _run(argv, cwd=primary_dir, env=env_overrides, check=False, capture=False)
        rc_code = proc.returncode
    else:
        merged_env = os.environ.copy()
        merged_env.update(env_overrides)
        chunks: list[str] = []
        with subprocess.Popen(
            argv,
            cwd=str(primary_dir),
            env=merged_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        ) as child:
            assert child.stdout is not None
            for line in child.stdout:
                print(line, end="", flush=True)
                chunks.append(line)
            rc_code = child.wait()
        captured = "".join(chunks)
    if rc_code != 0:
        print(f"[build] runtime exited with code {rc_code}", file=sys.stderr)
        return rc_code

    results = [
        check_worktree_gate(repo_cfg["name"], wt, card_id=args.card_id, branch_prefix=branch_prefix)
        for repo_cfg, wt in repo_wts
    ]
    report_path = write_report(batch_dir, args.card_id, branch, runtime_name, results, captured)
    print(f"[build] report written to {report_path}")
    _print_gate_results(results)

    if not all(r.passed for r in results):
        print("[build] Quality Gate FAILED. Not pushing or creating PRs.", file=sys.stderr)
        send_notification(
            f"run-card build {args.card_id}: GATE FAILED",
            f"Branch `{branch}` failed Quality Gate. See `{report_path}`",
            project=project_key,
        )
        return 1

    if args.no_pr:
        print("[build] --no-pr set; skipping push and Draft PR creation.")
        return 0

    slug = derive_slug_from_prompt(prompt_path, args.card_id)
    pr_title = f"{branch_prefix}-{args.card_id}: {slug}" if branch_prefix else f"{args.card_id}: {slug}"
    pr_body = f"Automated draft PR for `{branch}`.\n\n- Quality Gate: PASS\n- Report: `{report_path.name}`"

    for repo_cfg, wt in repo_wts:
        _git(wt, "push", "-u", "origin", branch)
        existing = _run(
            ["gh", "pr", "list", "--head", branch, "--json", "url", "--jq", ".[0].url"],
            cwd=wt,
            check=False,
        )
        if existing.returncode == 0 and existing.stdout.strip():
            print(f"[pr] {repo_cfg['name']}: already exists ({existing.stdout.strip()})")
            continue
        pr_proc = _run(
            [
                "gh", "pr", "create", "--draft",
                "--base", repo_cfg["pr_target"],
                "--head", branch,
                "--title", pr_title,
                "--body", pr_body,
            ],
            cwd=wt,
            check=False,
        )
        if pr_proc.returncode != 0:
            print(f"[pr] {repo_cfg['name']}: failed: {pr_proc.stderr.strip()}", file=sys.stderr)
            return pr_proc.returncode
        print(f"[pr] {repo_cfg['name']}: created {pr_proc.stdout.strip()}")

    send_notification(
        f"run-card build {args.card_id}: PASS",
        f"Draft PR(s) ready on `{branch}`. Report: `{report_path}`",
        project=project_key,
    )
    return 0


def _print_gate_results(results: list[RepoGateResult]) -> None:
    for r in results:
        status = "PASS" if r.passed else "FAIL"
        print(
            f"[gate] {r.repo_name}: {status} "
            f"(red={r.red_sha[:8] if r.red_sha else 'none'}, commits_after={r.commits_after_red}, "
            f"dirty={len(r.dirty_files)}, modified_red={len(r.modified_red_files)})"
        )
        for err in r.errors:
            print(f"       - {err}")


def cmd_check(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    _, project_cfg, _, _, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project
    )
    branch_prefix = (project_cfg.get("branch_prefix") or "").strip()
    results = [
        check_worktree_gate(
            repo_cfg["name"],
            worktree_path(cfg, branch, repo_cfg["name"]),
            card_id=args.card_id,
            branch_prefix=branch_prefix,
        )
        for repo_cfg in target_repos
    ]
    _print_gate_results(results)
    return 0 if all(r.passed for r in results) else 1


def _find_branch_for_card(cfg: dict[str, Any], card_id: str) -> tuple[str, list[str]]:
    """Resolve branch and candidate repo names from decision/prompt, or fallback to local worktrees."""
    try:
        _, _, _, _, _, branch, target_repos = resolve_card_branch_and_repos(cfg, card_id, role="any")
        return branch, [r["name"] for r in target_repos]
    except CardError:
        wt_root = Path(cfg["worktrees_root"])
        if wt_root.exists():
            for d in sorted(wt_root.iterdir(), reverse=True):
                if d.is_dir() and (f"-{card_id}-" in d.name or d.name.startswith(f"{card_id}-")):
                    repos = [r.name for r in d.iterdir() if r.is_dir()]
                    return d.name, repos
        raise CardError(f"Could not resolve branch for card {card_id} from prompts or {wt_root}")


def resolve_ios_repos(mac_repos: dict[str, str], card_repos: list[str], repo_arg: str | None) -> list[str]:
    """Resolve one or more target mobile repos from --repo (comma-separated) or card repos."""
    if repo_arg:
        selected: list[str] = []
        for raw in repo_arg.split(","):
            name = raw.strip()
            if not name:
                continue
            if name not in mac_repos:
                raise CardError(f"Repo '{name}' is not in mac_builder.repos: {', '.join(mac_repos)}")
            if name not in selected:
                selected.append(name)
        if not selected:
            raise CardError("No mobile repo specified")
        return selected

    mobile_matches = [r for r in card_repos if r in mac_repos]
    if mobile_matches:
        return mobile_matches
    raise CardError(
        f"No mobile repo inferred from card repos ({card_repos}). "
        f"Pass --repo ({', '.join(mac_repos)})."
    )


def cmd_ios(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    mac_cfg = cfg.get("mac_builder") or {}
    mac_repos: dict[str, str] = mac_cfg.get("repos") or {}
    user = mac_cfg.get("user")
    host = args.host or mac_cfg.get("host")
    if not user or not host:
        raise CardError("mac_builder.user and mac_builder.host must be configured in projects.yaml")

    branch, card_repos = _find_branch_for_card(cfg, args.card_id)
    selected_repos = resolve_ios_repos(mac_repos, card_repos, args.repo)

    # Default: open one dedicated Windows Terminal tab per mobile repo so the caller shell stays free.
    if not args.inline and not args.dry_run:
        if shutil.which("wt") is None:
            raise CardError("Windows Terminal ('wt') is not available in PATH (pass --inline to run here)")
        script_path = Path(__file__).resolve()
        tabs: list[tuple[str, Path, str]] = []
        for r in selected_repos:
            parts = [
                f"python '{script_path}' --config '{args.config}' ios {args.card_id} --repo {r} --inline",
            ]
            if args.host:
                parts.append(f"--host {args.host}")
            if args.force_native:
                parts.append("--force-native")
            if args.no_launch:
                parts.append("--no-launch")
            tabs.append((f"ios:{r}", script_path.parent.parent, " ".join(parts)))
        subprocess.Popen(build_wt_args(tabs))
        print(f"[ios] opened {len(tabs)} Windows Terminal tab(s): {', '.join(t[0] for t in tabs)}")
        return 0

    for repo_name in selected_repos:
        remote_dir = mac_repos[repo_name]
        ssh_target = f"{user}@{host}"
        mac_path_prefix = 'export LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8 PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"'
        # Force SSH for GitHub over non-interactive SSH so macOS Keychain (-25308) is bypassed.
        git_ssh = "git -c url.git@github.com:.insteadOf=https://github.com/"
        sync_script = (
            f"{mac_path_prefix} && "
            f"cd {remote_dir} && "
            f"OLD=$(git rev-parse HEAD) && "
            f"{git_ssh} fetch origin >/dev/null && "
            f"(git checkout {shlex.quote(branch)} >/dev/null || git checkout -b {shlex.quote(branch)} origin/{shlex.quote(branch)} >/dev/null) && "
            f"{git_ssh} pull --ff-only origin {shlex.quote(branch)} >/dev/null && "
            f"NEW=$(git rev-parse HEAD) && "
            f'git diff --name-only "$OLD" "$NEW"'
        )

        print(f"[ios] target={ssh_target} repo={repo_name} ({remote_dir}) branch={branch}")
        if args.dry_run:
            print(f"[dry-run] tab=ios:{repo_name} ssh {ssh_target} {shlex.quote(sync_script)}")
            if args.force_native:
                print(
                    f"[dry-run] action=native -> ssh {ssh_target} "
                    f"'{mac_path_prefix} && cd {remote_dir} && pnpm install && pnpm prebuild && pnpm ios'"
                )
            continue

        sync_proc = _run(["ssh", "-o", "BatchMode=yes", ssh_target, sync_script], check=False)
        if sync_proc.returncode != 0:
            print(sync_proc.stderr.strip() or sync_proc.stdout.strip(), file=sys.stderr)
            return sync_proc.returncode

        changed_files = [line.strip() for line in sync_proc.stdout.splitlines() if line.strip()]
        action = classify_ios_changes(changed_files, force_native=args.force_native)
        print(f"[ios] changed_files={len(changed_files)} action={action}")

        if action == "native":
            prep_proc = _run(
                ["ssh", "-o", "BatchMode=yes", ssh_target, f"{mac_path_prefix} && cd {remote_dir} && pnpm install && pnpm prebuild"],
                check=False,
                capture=False,
            )
            if prep_proc.returncode != 0:
                return prep_proc.returncode
        elif action == "install":
            install_proc = _run(
                ["ssh", "-o", "BatchMode=yes", ssh_target, f"{mac_path_prefix} && cd {remote_dir} && pnpm install"],
                check=False,
                capture=False,
            )
            if install_proc.returncode != 0:
                return install_proc.returncode
        else:
            print("[ios] JS-only change (skipping pnpm install / prebuild)")

        if args.no_launch:
            print(f"[ios] sync/{action} done (--no-launch set; reload or run `pnpm ios` in Warp)")
            continue

        # Interactive TTY so macOS keychain unlock (avoids codesign errSecInternalComponent)
        # and Expo's iPhone device picker both work right from Windows.
        unlock_kc = (
            "(security show-keychain-info ~/Library/Keychains/login.keychain-db >/dev/null 2>&1 "
            "|| security unlock-keychain ~/Library/Keychains/login.keychain-db)"
        )
        launch_proc = _run(
            ["ssh", "-t", "-o", "BatchMode=yes", ssh_target, f"{mac_path_prefix} && cd {remote_dir} && {unlock_kc} && pnpm ios"],
            check=False,
            capture=False,
        )
        if launch_proc.returncode != 0:
            return launch_proc.returncode
    return 0


# ----------------------------------------------------------------- notifications & concurrency locks

def load_discord_bot_config(repo_root: Path | None = None) -> dict[str, Any] | None:
    """Load gitignored state/discord.local.json if present."""
    root = repo_root or Path(__file__).resolve().parent.parent
    cfg_file = root / "state" / "discord.local.json"
    if not cfg_file.is_file():
        return None
    try:
        return json.loads(cfg_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def resolve_notify_url(repo_root: Path | None = None, project: str | None = None) -> str | None:
    """Read notification webhook/ntfy URL from RUN_CARD_NOTIFY_URL or gitignored state/[<project>/]notify.local.md."""
    env_url = (os.environ.get("RUN_CARD_NOTIFY_URL") or "").strip()
    if env_url:
        return env_url
    root = repo_root or Path(__file__).resolve().parent.parent
    candidates = []
    if project:
        candidates.append(root / "state" / project / "notify.local.md")
    candidates.append(root / "state" / "notify.local.md")
    for local_file in candidates:
        if local_file.is_file():
            for line in local_file.read_text(encoding="utf-8", errors="replace").splitlines():
                s = line.strip()
                if s.startswith("http://") or s.startswith("https://"):
                    return s
    return None


def send_notification(
    title: str,
    body: str,
    url: str | None = None,
    project: str | None = None,
    repo_root: Path | None = None,
) -> bool:
    """Send a best-effort push notification via Discord Bot REST API (per project), Discord/Slack webhook, or ntfy.sh."""
    # 1. Prefer the single Discord Bot (1 channel per project) when state/discord.local.json is configured.
    if not url:
        bot_cfg = load_discord_bot_config(repo_root)
        if bot_cfg and bot_cfg.get("bot_token"):
            channels = bot_cfg.get("channels") or {}
            channel_id = (channels.get(project) if project else None) or bot_cfg.get("default_channel_id")
            if channel_id:
                try:
                    api_url = f"https://discord.com/api/v10/channels/{channel_id}/messages"
                    content = f"**{title}**\n{body}"[:1950]
                    payload = json.dumps({"content": content}).encode("utf-8")
                    req = urllib.request.Request(
                        api_url,
                        data=payload,
                        headers={
                            "Authorization": f"Bot {bot_cfg['bot_token']}",
                            "Content-Type": "application/json",
                            "User-Agent": "run-card (https://github.com/caoh29/dev-skills, 1.0)",
                        },
                    )
                    with urllib.request.urlopen(req, timeout=5):
                        return True
                except Exception:
                    pass

    # 2. Fallback to webhook or ntfy.sh URL.
    target = url or resolve_notify_url(repo_root=repo_root, project=project)
    if not target:
        return False
    try:
        lower = target.lower()
        if "discord.com/api/webhooks" in lower or "discordapp.com/api/webhooks" in lower:
            payload = json.dumps({"content": f"**{title}**\n{body}"[:1950]}).encode("utf-8")
            req = urllib.request.Request(target, data=payload, headers={"Content-Type": "application/json", "User-Agent": "run-card"})
        elif "hooks.slack.com/" in lower:
            payload = json.dumps({"text": f"*{title}*\n{body}"}).encode("utf-8")
            req = urllib.request.Request(target, data=payload, headers={"Content-Type": "application/json"})
        else:
            req = urllib.request.Request(
                target,
                data=body.encode("utf-8"),
                headers={"Title": title, "User-Agent": "run-card"},
            )
        with urllib.request.urlopen(req, timeout=4):
            return True
    except Exception:
        return False


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        proc = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], text=True, capture_output=True, check=False)
        return str(pid) in proc.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


@contextmanager
def simulator_lock(device_name: str, lock_dir: Path | None = None, poll_sec: float = 3.0) -> Iterator[Path]:
    """Serialize E2E runs targeting the same iOS Simulator so parallel cards queue cleanly instead of colliding."""
    base = lock_dir or Path(tempfile.gettempdir())
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", device_name or "default")
    lock_file = base / f"run-card-sim-{safe}.lock"
    announced = False
    while True:
        if lock_file.exists():
            raw = lock_file.read_text(encoding="utf-8", errors="replace").strip()
            if raw.isdigit() and _pid_alive(int(raw)) and int(raw) != os.getpid():
                if not announced:
                    print(f"[e2e] waiting for Simulator '{device_name}' lock (held by PID {raw})...")
                    announced = True
                time.sleep(poll_sec)
                continue
            lock_file.unlink(missing_ok=True)
        lock_file.write_text(str(os.getpid()), encoding="utf-8")
        break
    try:
        yield lock_file
    finally:
        lock_file.unlink(missing_ok=True)


# ----------------------------------------------------------------- local dev stack

DEV_SERVICES: dict[str, dict[str, Any]] = {
    "reckn": {
        "default": ["api", "worker", "beat"],
        "aliases": {
            "backend": ["api", "worker", "beat"],
            "all": ["api", "worker", "beat", "dashboard"],
        },
        "services": {
            "api": {
                "repo": "reckn-backend",
                "subdir": "",
                "docker": True,
                "venv": r"env\Scripts\activate.ps1",
                "migrate": "python manage.py migrate",
                "cmd": "python manage.py runserver 0.0.0.0:8000",
            },
            "worker": {
                "repo": "reckn-backend",
                "subdir": "",
                "docker": True,
                "venv": r"env\Scripts\activate.ps1",
                "cmd": "python -m celery -A Reckn worker --pool=solo --loglevel=INFO",
            },
            "beat": {
                "repo": "reckn-backend",
                "subdir": "",
                "docker": True,
                "venv": r"env\Scripts\activate.ps1",
                "cmd": "python -m celery -A Reckn beat --loglevel=INFO",
            },
            "dashboard": {
                "repo": "dashboard",
                "subdir": "",
                "docker": False,
                "cmd": "pnpm start",
            },
        },
    },
    "nomina": {
        "default": ["backend", "frontend"],
        "aliases": {
            "all": ["backend", "frontend"],
        },
        "services": {
            "backend": {
                "repo": "mi-nomina",
                "subdir": "backend-django",
                "docker": True,
                "venv": r"venv\Scripts\activate.ps1",
                "migrate": "python manage.py migrate",
                "cmd": "python manage.py runserver",
            },
            "frontend": {
                "repo": "mi-nomina",
                "subdir": "frontend-web",
                "docker": False,
                "cmd": "pnpm dev",
            },
        },
    },
    "buyer": {
        "default": ["backend", "web"],
        "aliases": {
            "all": ["backend", "web"],
        },
        "services": {
            "backend": {
                "repo": "888buyer-backend",
                "subdir": "",
                "docker": False,
                "cmd": "pnpm dev",
            },
            "web": {
                "repo": "888buyer-web",
                "subdir": "",
                "docker": False,
                "cmd": "pnpm dev",
            },
        },
    },
}


def resolve_dev_services(project: str, only_arg: str | None) -> list[str]:
    """Expand --only tokens (supporting aliases like 'backend' or 'all') into ordered unique service names."""
    spec = DEV_SERVICES[project]
    if not only_arg:
        return list(spec["default"])

    aliases = spec.get("aliases", {})
    valid = spec["services"]
    selected: list[str] = []
    for raw in only_arg.split(","):
        token = raw.strip().lower()
        if not token:
            continue
        expanded = aliases.get(token, [token])
        for name in expanded:
            if name not in valid:
                choices = sorted(set(valid) | set(aliases))
                raise CardError(f"Unknown service '{name}' for {project}. Valid: {', '.join(choices)}")
            if name not in selected:
                selected.append(name)
    if not selected:
        raise CardError(f"No services selected for {project}")
    return selected


def build_dev_launch_plan(
    cfg: dict[str, Any],
    project: str,
    only_arg: str | None = None,
    card_id: str | None = None,
    migrate: bool = False,
    no_docker: bool = False,
    dry_run: bool = False,
    port: int | None = None,
) -> tuple[list[Path], list[tuple[str, Path, str]]]:
    """Return (docker_dirs, [(tab_title, cwd, ps_command), ...])."""
    services = resolve_dev_services(project, only_arg)
    proj_cfg = cfg["projects"][project]
    repo_paths = {r["name"]: Path(r["path"]) for r in proj_cfg["repos"]}

    branch: str | None = None
    if card_id:
        branch, _ = _find_branch_for_card(cfg, card_id)

    docker_dirs: list[Path] = []
    tabs: list[tuple[str, Path, str]] = []
    for svc_name in services:
        svc = DEV_SERVICES[project]["services"][svc_name]
        main_base = repo_paths[svc["repo"]]
        base = main_base
        if branch:
            wt = worktree_path(cfg, branch, svc["repo"])
            if wt.exists():
                base = wt
                if not dry_run:
                    hydrate_worktree(main_base, wt)
        cwd = base / svc["subdir"] if svc["subdir"] else base

        if svc.get("docker") and not no_docker and cwd not in docker_dirs:
            docker_dirs.append(cwd)

        parts: list[str] = []
        if svc.get("venv"):
            parts.append(f". .\\{svc['venv']}")
        if migrate and svc.get("migrate"):
            parts.append(svc["migrate"])
        run_cmd = svc["cmd"]
        if port and "runserver" in run_cmd:
            run_cmd = re.sub(r"runserver(?:\s+\S+)?", f"runserver 0.0.0.0:{port}", run_cmd)
        parts.append(run_cmd)
        tabs.append((f"{project}:{svc_name}", cwd, "; ".join(parts)))

    return docker_dirs, tabs


def _encode_ps_command(ps_cmd: str) -> str:
    """UTF-16LE base64 for PowerShell -EncodedCommand (avoids wt.exe splitting on ';')."""
    return base64.b64encode(ps_cmd.encode("utf-16-le")).decode("ascii")


def build_wt_args(tabs: list[tuple[str, Path, str]]) -> list[str]:
    """Build Windows Terminal CLI args with EncodedCommand so ';' inside commands never splits tabs."""
    wt_args: list[str] = ["wt"]
    for idx, (title, cwd, ps_cmd) in enumerate(tabs):
        if idx > 0:
            wt_args.extend([";", "new-tab"])
        wt_args.extend(
            ["--title", title, "-d", str(cwd), "powershell", "-NoExit", "-EncodedCommand", _encode_ps_command(ps_cmd)]
        )
    return wt_args


def cmd_dev(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    docker_dirs, tabs = build_dev_launch_plan(
        cfg,
        project=args.project,
        only_arg=args.only,
        card_id=args.card,
        migrate=args.migrate,
        no_docker=args.no_docker,
        dry_run=args.dry_run,
        port=getattr(args, "port", None),
    )

    for d in docker_dirs:
        if args.dry_run:
            print(f"[dry-run] docker compose -f {d / 'docker-compose.yml'} up -d (cwd={d})")
        else:
            print(f"[dev] docker compose up -d in {d}")
            _run(["docker", "compose", "up", "-d"], cwd=d, capture=False)

    wt_args = build_wt_args(tabs)

    if args.dry_run:
        for title, cwd, ps_cmd in tabs:
            print(f"[dry-run] tab={title} cwd={cwd} cmd={ps_cmd}")
        return 0

    if shutil.which("wt") is None:
        raise CardError("Windows Terminal ('wt') is not available in PATH")
    subprocess.Popen(wt_args)
    print(f"[dev] opened {len(tabs)} Windows Terminal tab(s) for {args.project}: {', '.join(t[0] for t in tabs)}")
    return 0


# ----------------------------------------------------------------- ship (checks -> merge -> pull -> Odoo -> Engram -> clean)

def classify_pr_checks(rollup: list[dict[str, Any]] | None) -> tuple[str, list[str]]:
    """Classify GitHub statusCheckRollup into ('PASS'|'PENDING'|'FAIL', details)."""
    if not rollup:
        return "PASS", ["no CI checks configured"]

    failing: list[str] = []
    pending: list[str] = []
    for item in rollup:
        name = item.get("name") or item.get("context") or "check"
        status = (item.get("status") or "").upper()
        conclusion = (item.get("conclusion") or item.get("state") or "").upper()

        if conclusion in ("FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE"):
            failing.append(f"{name}={conclusion}")
        elif status in ("QUEUED", "IN_PROGRESS", "PENDING", "WAITING", "REQUESTED") or conclusion in ("", "PENDING"):
            pending.append(f"{name}={status or conclusion or 'PENDING'}")

    if failing:
        return "FAIL", failing
    if pending:
        return "PENDING", pending
    return "PASS", [f"{len(rollup)} check(s) green"]


def extract_ship_note(
    card_id: str,
    branch: str,
    pr_urls: list[str],
    batch_dir: Path | None = None,
    explicit_note: str | None = None,
) -> str:
    """Resolve plain-text English chatter note: --note > reports/<id>.md Odoo section > auto summary."""
    if explicit_note and explicit_note.strip():
        return explicit_note.strip()

    if batch_dir:
        report_path = batch_dir / "reports" / f"{card_id}.md"
        if report_path.exists():
            text = report_path.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"(?im)^#{2,4}\s*Odoo(?:\s+note)?\s*\n+(.+?)(?=\n#{1,4}\s|\n```|\Z)", text, re.DOTALL)
            if m and m.group(1).strip():
                return m.group(1).strip()

    links = ", ".join(pr_urls) if pr_urls else "(no PRs)"
    return f"Shipped {branch} to integration branch. PR(s): {links}"


def format_odoo_note_html(plain_note: str) -> str:
    """Wrap plain text lines as safe HTML paragraphs for Odoo mt_note chatter."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", plain_note.strip()) if p.strip()]
    if not paragraphs:
        return "<p>Shipped.</p>"
    return "".join(f"<p>{html.escape(p).replace(chr(10), '<br/>')}</p>" for p in paragraphs)


def _wiki_root(cfg: dict[str, Any]) -> Path:
    env = os.environ.get("LLM_WIKI")
    return Path(env) if env else Path(cfg.get("wiki_root_default", "C:/Users/crono/GIT/appxcale/llm-wiki"))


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
    wiki_dir = _wiki_root(cfg)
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


def _sync_local_integration(repo_cfg: dict[str, Any], branch: str) -> str:
    """Fetch origin/<integration> and fast-forward main checkout if clean."""
    repo_path = Path(repo_cfg["path"])
    integration = repo_cfg["integration_branch"]
    _git(repo_path, "fetch", "origin", integration, check=False)

    dirty = _git(repo_path, "status", "--porcelain", check=False).stdout.strip()
    if dirty:
        return f"fetched only (dirty working tree at {repo_path})"

    cur = _git(repo_path, "branch", "--show-current", check=False).stdout.strip()
    if cur == branch:
        _git(repo_path, "checkout", integration, check=False)
        cur = _git(repo_path, "branch", "--show-current", check=False).stdout.strip()

    if cur == integration:
        pull = _git(repo_path, "pull", "--ff-only", "origin", integration, check=False)
        if pull.returncode == 0:
            return f"pulled {integration}"
        return f"pull failed ({pull.stderr.strip()})"
    return f"fetched only (checked out on '{cur}')"


def build_fix_command(
    runtime_name: str,
    runtime_cfg: dict[str, Any],
    primary_dir: Path,
    extra_dirs: list[Path],
    decision_path: Path,
    branch: str,
    feedback: str | None,
    interactive: bool,
    use_herdr: bool = False,
    herdr_available: bool | None = None,
    model: str | None = None,
    effort: str | None = None,
    notes_path: Path | None = None,
) -> tuple[list[str], dict[str, str]]:
    """Build (argv, env_overrides) for a QA iteration session on an existing card worktree."""
    cmd = str(runtime_cfg.get("cmd") or runtime_name)
    raw_env = runtime_cfg.get("env") or {}
    env_overrides = {k: os.path.expanduser(str(v)) for k, v in raw_env.items()}

    add_dir_args: list[str] = []
    for d in extra_dirs:
        add_dir_args.extend(["--add-dir", str(d)])

    model_args: list[str] = ["--model", model] if model else []
    effort_args: list[str] = ["--effort", effort] if effort else []

    dec_ref = f"Context: {decision_path}. " if decision_path.exists() else ""
    notes_ref = (
        f"Handoff notes: read `{notes_path}` first if it exists (contains prior E2E findings, bugs, and confirmations); "
        f"before finishing, append a concise 3-6 bullet `## Fix (<timestamp>)` summary (what changed + commit SHA) to `{notes_path}` so the next E2E session has full context without bloat. "
        if notes_path
        else ""
    )
    if feedback:
        prompt_arg = (
            f"QA iteration on branch {branch}. {dec_ref}{notes_ref}"
            f"Apply this feedback, add/update tests as needed, run repo checks, and commit cleanly: {feedback}"
        )
    else:
        prompt_arg = (
            f"QA iteration on branch {branch}. {dec_ref}{notes_ref}"
            f"Inspect git log, git status, and the handoff notes, then address the open bugs or wait for Camilo's QA feedback."
        )

    if runtime_name == "agy" or cmd == "agy":
        argv = (
            [cmd, *model_args, *effort_args, *add_dir_args, "-i", prompt_arg]
            if interactive
            else [cmd, "--dangerously-skip-permissions", *model_args, *effort_args, *add_dir_args, "-p", prompt_arg]
        )
    elif runtime_name == "opencode" or cmd == "opencode":
        argv = [cmd, str(primary_dir)] if interactive else [cmd, "run", *model_args, "--auto", prompt_arg]
    elif runtime_name in ("claude-max", "claude-pro") or cmd == "claude":
        sep = ["--"] if add_dir_args else []
        argv = (
            [cmd, *model_args, *effort_args, *add_dir_args, *sep, prompt_arg]
            if interactive
            else [cmd, "-p", "--permission-mode", "auto", *model_args, *effort_args, *add_dir_args, *sep, prompt_arg]
        )
    else:
        raise CardError(f"Unsupported runtime: {runtime_name}")

    if use_herdr:
        has_herdr = herdr_available if herdr_available is not None else (shutil.which("herdr") is not None)
        if has_herdr:
            argv = ["herdr", *argv]

    return argv, env_overrides


def cmd_fix(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    _, _, batch_dir, _, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project, repos_arg=args.repos
    )
    runtime_name = args.runtime
    if runtime_name not in cfg.get("runtimes", {}):
        raise CardError(f"Unknown runtime '{runtime_name}'")

    wts = [
        ensure_worktree(repo_cfg, branch, worktree_path(cfg, branch, repo_cfg["name"]), dry_run=args.dry_run)
        for repo_cfg in target_repos
    ]
    primary_dir, extra_dirs = wts[0], wts[1:]
    decision_path = batch_dir / "decisions" / f"{args.card_id}.md"
    notes_path = batch_dir / "reports" / f"{args.card_id}-notes.md"
    interactive = args.interactive or not args.feedback

    argv, env_overrides = build_fix_command(
        runtime_name=runtime_name,
        runtime_cfg=cfg["runtimes"][runtime_name],
        primary_dir=primary_dir,
        extra_dirs=extra_dirs,
        decision_path=decision_path,
        branch=branch,
        feedback=args.feedback,
        interactive=interactive,
        use_herdr=args.herdr,
        model=args.model,
        effort=args.effort,
        notes_path=notes_path,
    )

    print(f"[fix] card={args.card_id} branch={branch} mode={'interactive' if interactive else 'headless'} runtime={runtime_name}")
    print(f"[fix] cwd={primary_dir} cmd={' '.join(shlex.quote(a) for a in argv)}")
    if env_overrides:
        print(f"[fix] env={env_overrides}")
    if args.dry_run:
        return 0

    before_shas = {
        repo_cfg["name"]: _git(wt, "rev-parse", "HEAD", check=False).stdout.strip()
        for repo_cfg, wt in zip(target_repos, wts)
    }

    proc = _run(argv, cwd=primary_dir, env=env_overrides, check=False, capture=False)
    if proc.returncode != 0:
        return proc.returncode

    if args.no_push or interactive:
        return 0

    for repo_cfg, wt in zip(target_repos, wts):
        after_sha = _git(wt, "rev-parse", "HEAD", check=False).stdout.strip()
        dirty = _git(wt, "status", "--porcelain", check=False).stdout.strip()
        if dirty:
            print(f"[fix] {repo_cfg['name']}: working tree dirty; skipping auto-push.", file=sys.stderr)
            continue
        if after_sha and after_sha != before_shas.get(repo_cfg["name"]):
            push = _git(wt, "push", "origin", branch, check=False)
            if push.returncode != 0:
                print(f"[fix] {repo_cfg['name']}: push failed: {push.stderr.strip()}", file=sys.stderr)
                return push.returncode
            print(f"[fix] {repo_cfg['name']}: pushed new commit(s) to {branch}")

    return 0


def cmd_ship(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    _, project_cfg, batch_dir, _, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project, repos_arg=args.repos
    )
    branch_prefix = (project_cfg.get("branch_prefix") or "").strip()
    tag = f"{branch_prefix}-{args.card_id}" if branch_prefix else args.card_id

    # 1. Inspect open/merged PRs and CI checks across every target repo.
    pr_records: list[dict[str, Any]] = []
    blocked = False
    for repo_cfg in target_repos:
        repo_path = Path(repo_cfg["path"])
        view = _run(
            [
                "gh", "pr", "view", branch,
                "--json", "number,url,title,state,isDraft,mergeable,baseRefName,statusCheckRollup",
            ],
            cwd=repo_path,
            check=False,
        )
        if view.returncode != 0:
            pr_records.append({"repo_cfg": repo_cfg, "pr": None, "check_state": "NONE", "details": ["no PR found"]})
            continue
        pr = json.loads(view.stdout)
        check_state, details = classify_pr_checks(pr.get("statusCheckRollup"))
        pr_records.append({"repo_cfg": repo_cfg, "pr": pr, "check_state": check_state, "details": details})
        if pr.get("state") == "OPEN" and check_state in ("FAIL", "PENDING") and not args.skip_checks:
            blocked = True

    pr_urls = [rec["pr"]["url"] for rec in pr_records if rec["pr"]]
    plain_note = extract_ship_note(args.card_id, branch, pr_urls, batch_dir=batch_dir, explicit_note=args.note)
    note_html = format_odoo_note_html(plain_note)

    print(f"[ship] card={tag} branch={branch} project={project_cfg['odoo_project_name']} (id={project_cfg['odoo_project_id']})")
    for rec in pr_records:
        name = rec["repo_cfg"]["name"]
        pr = rec["pr"]
        if not pr:
            print(f"  - {name}: no PR for branch {branch}")
            continue
        draft_lbl = " [DRAFT]" if pr.get("isDraft") else ""
        print(
            f"  - {name}: PR #{pr['number']}{draft_lbl} ({pr['state']} -> {pr['baseRefName']}) "
            f"checks={rec['check_state']} ({', '.join(rec['details'])}) {pr['url']}"
        )

    print(f"  - Odoo: move to '{args.stage}' + post chatter note: {plain_note}")
    print(f"  - Engram: save shipped decision (project={target_repos[0]['name']})")
    print(f"  - Worktrees: {'keep' if args.keep_worktrees else 'clean'}")

    if not pr_urls and not args.allow_no_pr:
        print(
            f"error: no PRs found for branch {branch}. "
            f"Push and open PRs first (e.g. `run-card pr {args.card_id}`), or pass --allow-no-pr.",
            file=sys.stderr,
        )
        return 1

    if blocked:
        print("error: PR checks are not green (pass --skip-checks to override).", file=sys.stderr)
        return 1

    if args.dry_run:
        print("[dry-run] no PRs merged, no Odoo/Engram writes, no worktrees removed.")
        return 0

    if not args.yes:
        ans = input("Proceed with merge, local pull, Odoo update, Engram save, and clean? [y/N]: ").strip().lower()
        if ans not in ("y", "yes"):
            print("[ship] aborted by user.")
            return 1

    # 2. Mark Draft PRs ready, merge with --merge, and pull local integration branch.
    for rec in pr_records:
        repo_cfg = rec["repo_cfg"]
        repo_path = Path(repo_cfg["path"])
        pr = rec["pr"]
        if pr and pr.get("state") == "OPEN":
            if pr.get("isDraft"):
                rdy = _run(["gh", "pr", "ready", str(pr["number"])], cwd=repo_path, check=False)
                if rdy.returncode != 0:
                    print(f"[ship] {repo_cfg['name']}: gh pr ready failed: {rdy.stderr.strip()}", file=sys.stderr)
                    return rdy.returncode
            mrg = _run(["gh", "pr", "merge", str(pr["number"]), "--merge"], cwd=repo_path, check=False)
            if mrg.returncode != 0:
                print(f"[ship] {repo_cfg['name']}: gh pr merge failed: {mrg.stderr.strip()}", file=sys.stderr)
                return mrg.returncode
            print(f"[ship] {repo_cfg['name']}: merged PR #{pr['number']}")
        sync_msg = _sync_local_integration(repo_cfg, branch)
        print(f"[ship] {repo_cfg['name']}: local {sync_msg}")

    # 3. Post Odoo chatter note and move to In Review (with read-back).
    if not args.no_odoo:
        odoo_res = ship_update_odoo(
            cfg,
            project_id=int(project_cfg["odoo_project_id"]),
            card_id=args.card_id,
            stage_name=args.stage,
            note_html=note_html,
        )
        print(f"[ship] Odoo updated: stage='{odoo_res['stage']}' note_id={odoo_res['note_id']} ({odoo_res['name']})")

    # 4. Save shipped summary in Engram and clean worktrees.
    if not args.no_engram and shutil.which("engram"):
        title = f"Shipped {tag} ({branch})"
        body = (
            f"What: Merged PR(s) for {branch} and moved Odoo #{args.card_id} to {args.stage}. "
            f"Where: {', '.join(r['name'] for r in target_repos)}. "
            f"PRs: {', '.join(pr_urls) or 'none'}."
        )
        eg = _run(
            ["engram", "save", title, body, "--type", "decision", "--project", target_repos[0]["name"], "--scope", "project"],
            check=False,
        )
        if eg.returncode == 0:
            print(f"[ship] Engram saved: {title}")
        else:
            print(f"[ship] Engram save warning: {(eg.stderr or eg.stdout).strip()}", file=sys.stderr)

    if not args.keep_worktrees:
        clean_args = argparse.Namespace(card_id=args.card_id, force=False, dry_run=False)
        cmd_clean(clean_args, cfg)

    return 0


def collect_worktree_status(cfg: dict[str, Any], include_pr: bool = True) -> list[dict[str, Any]]:
    """Inspect every active worktree under worktrees_root."""
    wt_root = Path(cfg["worktrees_root"])
    if not wt_root.exists():
        return []

    integration_by_repo = {
        r["name"]: r["integration_branch"]
        for proj in cfg.get("projects", {}).values()
        for r in proj.get("repos", [])
    }

    rows: list[dict[str, Any]] = []
    for branch_dir in sorted(wt_root.iterdir()):
        if not branch_dir.is_dir():
            continue
        branch = branch_dir.name
        for wt in sorted(branch_dir.iterdir()):
            if not wt.is_dir() or not (wt / ".git").exists():
                continue
            repo_name = wt.name
            dirty_lines = [l for l in _git(wt, "status", "--porcelain", check=False).stdout.splitlines() if l.strip()]
            integration = integration_by_repo.get(repo_name, "dev")
            ahead_proc = _git(wt, "rev-list", "--count", f"origin/{integration}..HEAD", check=False)
            ahead = ahead_proc.stdout.strip() if ahead_proc.returncode == 0 else "?"

            pr_str = "-"
            checks_str = "-"
            if include_pr and shutil.which("gh"):
                view = _run(
                    ["gh", "pr", "view", branch, "--json", "number,state,isDraft,statusCheckRollup"],
                    cwd=wt,
                    check=False,
                )
                if view.returncode == 0 and view.stdout.strip():
                    pr = json.loads(view.stdout)
                    draft = " DRAFT" if pr.get("isDraft") else ""
                    pr_str = f"#{pr['number']} ({pr['state']}{draft})"
                    c_state, c_details = classify_pr_checks(pr.get("statusCheckRollup"))
                    checks_str = f"{c_state} ({', '.join(c_details)})"

            rows.append(
                {
                    "branch": branch,
                    "repo": repo_name,
                    "dirty": len(dirty_lines),
                    "ahead": ahead,
                    "pr": pr_str,
                    "checks": checks_str,
                }
            )
    return rows


def cmd_status(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    rows = collect_worktree_status(cfg, include_pr=not args.no_pr)
    if not rows:
        print(f"[status] no active worktrees under {cfg['worktrees_root']}")
        return 0

    print("| Branch | Repo | Tree | Ahead | PR | Checks |")
    print("|---|---|---|---:|---|---|")
    for r in rows:
        tree = "clean" if r["dirty"] == 0 else f"{r['dirty']} dirty"
        print(f"| `{r['branch']}` | `{r['repo']}` | {tree} | {r['ahead']} | {r['pr']} | {r['checks']} |")
    return 0


def extract_e2e_scenario(decision_path: Path) -> str | None:
    """Extract the `## E2E scenario` section body from decisions/<id>.md, if present."""
    if not decision_path.exists():
        return None
    text = decision_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"(?im)^##\s*E2E\s+scenario\s*\n+(.+?)(?=\n##\s|\Z)", text, re.DOTALL)
    if not m:
        return None
    body = m.group(1).strip()
    return body or None


def _resolve_e2e_repo_dirs(
    cfg: dict[str, Any],
    project_cfg: dict[str, Any],
    branch: str,
    target_repos: list[dict[str, Any]],
) -> list[tuple[str, Path]]:
    """Return existing local repo dirs for E2E (card repos + project backend, preferring worktrees)."""
    seen: set[str] = set()
    candidates: list[dict[str, Any]] = []
    for r in target_repos:
        name = r.get("name")
        if name and name not in seen:
            seen.add(name)
            candidates.append(r)
    for r in project_cfg.get("repos") or []:
        name = r.get("name")
        if r.get("kind") == "backend" and name and name not in seen:
            seen.add(name)
            candidates.append(r)

    resolved: list[tuple[str, Path]] = []
    for r in candidates:
        wt = worktree_path(cfg, branch, r["name"])
        if wt.exists():
            resolved.append((r["name"], wt))
        elif r.get("path"):
            p = Path(r["path"])
            if p.exists():
                resolved.append((r["name"], p))
    return resolved


def build_e2e_prompt(
    card_id: str,
    branch: str,
    repo_name: str,
    ssh_target: str,
    simulator: str,
    scenario: str,
    evidence_dir: Path,
    qa_accounts_path: Path | None = None,
    notes_path: Path | None = None,
    repo_dirs: list[tuple[str, Path]] | None = None,
) -> str:
    remote_tmp = f"/tmp/e2e-{card_id}"
    repos_block = ""
    if repo_dirs:
        repo_lines = "\n".join(f"- `{name}`: `{path}`" for name, path in repo_dirs)
        repos_block = (
            f"## Local Card Repos (already added via --add-dir)\n"
            f"{repo_lines}\n"
            f"Use these repos to inspect backend/mobile routes and models directly, answer implementation questions from code, "
            f"or run local backend management commands (e.g. settlement/fixtures) when a step requires it.\n\n"
        )
    qa_line = (
        f"0. Staging QA test accounts & reusable QA entity mappings live locally at `{qa_accounts_path}` — read it first. "
        f"If Camilo confirms any reusable QA fact during this session (venue login, Colombian venue, display-name <-> email mapping, safe QA venue), "
        f"update `{qa_accounts_path}` immediately so future runs never re-ask. NEVER print passwords in reports or screenshots.\n"
        if qa_accounts_path and qa_accounts_path.exists()
        else ""
    )
    notes_line = (
        f"0b. Card handoff notes live at `{notes_path}` — read it first if it exists (contains prior E2E runs, bugs found, fixes landed, and Camilo's confirmations for this card; do not re-ask already-confirmed facts). "
        f"Before ending this session, append a concise 5-10 bullet `## E2E ({repo_name})` summary to `{notes_path}` "
        f"(steps passed, exact bugs/blockers left, confirmed test env facts, and the exact `E2E VERDICT:` + `FAILED STEP:` lines — keep it short, no raw logs).\n"
        if notes_path
        else ""
    )
    fixture_line = (
        f"0c. Solve missing QA setup before giving up: reuse existing QA accounts first; if a step requires a state none of them have "
        f"(e.g. draft profile, hidden organizer, past/finished event), create disposable dev/staging QA fixtures prefixed "
        f"`qa-e2e-{card_id}-*@yopmail.com` (accounts) or `QA E2E {card_id}` (events/records), or run backend management commands from the local backend repo above. "
        f"Never touch real users or non-QA venues. Clean up disposable fixtures before closing (or list any leftovers in `{notes_path or 'your report'}`). "
        f"Reserve `BLOCKED` strictly for unresolved business-rule ambiguities or missing external credentials/secrets.\n"
    )
    return (
        f"You are running automated mobile E2E QA for card {card_id} ({branch}, repo {repo_name}) "
        f"on the Mac iOS Simulator '{simulator}' over SSH ({ssh_target}).\n\n"
        f"{repos_block}"
        f"## E2E Scenario (from decisions/{card_id}.md)\n{scenario}\n\n"
        f"## Instructions\n"
        f"{qa_line}"
        f"{notes_line}"
        f"{fixture_line}"
        f"1. Run all agent-device commands on the Mac via:\n"
        f"   ssh -o BatchMode=yes {ssh_target} 'export LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8 PATH=\"/opt/homebrew/bin:/usr/local/bin:$PATH\"; agent-device ...'\n"
        f"2. Discover the installed app id if needed (`agent-device apps`), then `agent-device open <app> --foreground`.\n"
        f"3. Execute every step in the E2E scenario using `press`/`fill`/`scroll` with `--settle`, verifying named expectations with `wait text`, `is`, `get`, or `find text ... exists`.\n"
        f"4. Capture key screenshots on the Mac into {remote_tmp}/ and copy them to `{evidence_dir}` via `scp`.\n"
        f"5. Always finish with `agent-device close`.\n"
        f"6. End your response (and your `{notes_path}` entry) with these exact two lines (never emit bare `FAIL`):\n"
        f"   E2E VERDICT: PASS | FAIL_PRODUCT | FAIL_ENV | BLOCKED\n"
        f"   FAILED STEP: <step number/name, or none>\n"
        f"   (Use FAIL_PRODUCT for confirmed code/UI bugs, FAIL_ENV for Metro/Redis/Simulator crashes, BLOCKED for unresolved business-rule ambiguities or missing external credentials/secrets.)\n"
    )


VERDICT_RE = re.compile(r"(?im)^E2E\s+VERDICT\s*:\s*([A-Z_]+)(.*)$")
FAILED_STEP_RE = re.compile(r"(?im)^FAILED\s+STEP\s*:\s*(.+)$")


def parse_e2e_verdict(text: str) -> tuple[str, str]:
    """Parse the last (verdict, failed_step) from E2E output or notes.

    Returns verdict in {'PASS', 'FAIL_PRODUCT', 'FAIL_ENV', 'BLOCKED', 'UNKNOWN'} and failed_step ('' if none).
    """
    verdict = "UNKNOWN"
    for m in VERDICT_RE.finditer(text or ""):
        raw = m.group(1).upper()
        tail = (m.group(2) or "").lower()
        if raw == "PASS":
            verdict = "PASS"
        elif raw in ("FAIL_PRODUCT", "FAIL_ENV", "BLOCKED"):
            verdict = raw
        elif raw == "FAIL":
            verdict = "BLOCKED" if "blocked" in tail else "FAIL_PRODUCT"

    failed_step = ""
    for m in FAILED_STEP_RE.finditer(text or ""):
        val = m.group(1).strip()
        failed_step = "" if val.lower() in ("none", "n/a", "-") else val

    return verdict, failed_step


def decide_heal_action(
    verdict: str,
    failed_step: str,
    prev_failed_step: str | None,
    attempt: int,
    max_heal: int,
) -> tuple[str, str]:
    """Pure convergence decision: returns (action, reason).

    Actions: 'done' | 'heal_product' | 'heal_env' | 'stop'
    """
    if verdict == "PASS":
        return "done", "E2E passed"
    if verdict == "BLOCKED":
        return "stop", "blocked on business rule, credentials, or staging prerequisite (escalating to human)"
    if verdict == "UNKNOWN":
        return "stop", "no structured E2E VERDICT found (escalating to human)"
    if attempt >= max_heal:
        return "stop", f"max-heal budget ({max_heal}) exhausted"
    if verdict == "FAIL_ENV":
        return "heal_env", "environment/Metro/Simulator failure; restarting remote Metro and retrying E2E"
    if verdict == "FAIL_PRODUCT":
        if failed_step and prev_failed_step and failed_step.lower() == prev_failed_step.lower():
            return "stop", f"stagnation detected: step '{failed_step}' failed twice in a row"
        return "heal_product", f"product failure ({failed_step or 'unspecified step'}); launching fix then retrying E2E"
    return "stop", f"unhandled verdict '{verdict}'"


def _cmd_e2e_once(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    mac_cfg = cfg.get("mac_builder") or {}
    mac_repos: dict[str, str] = mac_cfg.get("repos") or {}
    user = mac_cfg.get("user")
    host = args.host or mac_cfg.get("host")
    if not user or not host:
        raise CardError("mac_builder.user and mac_builder.host must be configured in projects.yaml")

    project_key, project_cfg, batch_dir, _, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project
    )
    selected_repos = resolve_ios_repos(mac_repos, [r["name"] for r in target_repos], args.repo)
    repo_name = selected_repos[0]
    remote_dir = mac_repos[repo_name]
    ssh_target = f"{user}@{host}"
    repo_dirs = _resolve_e2e_repo_dirs(cfg, project_cfg, branch, target_repos)

    decision_path = batch_dir / "decisions" / f"{args.card_id}.md"
    scenario = (args.scenario or "").strip() or extract_e2e_scenario(decision_path)
    if not scenario:
        raise CardError(
            f"No E2E scenario found in {decision_path}. Pass --scenario '...' or add `## E2E scenario` to the decision record."
        )

    runtime_name = args.runtime
    if runtime_name not in cfg.get("runtimes", {}):
        raise CardError(f"Unknown runtime '{runtime_name}'")

    evidence_dir = batch_dir / "reports" / f"{args.card_id}-e2e"
    notes_path = batch_dir / "reports" / f"{args.card_id}-notes.md"
    qa_accounts_path = Path(__file__).resolve().parent.parent / "state" / project_key / "qa-accounts.local.md"
    mac_env = 'export LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8 PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"'
    git_ssh = "git -c url.git@github.com:.insteadOf=https://github.com/"
    sim_q = shlex.quote(args.device)
    prep_cmd = (
        f"{mac_env} && "
        f"mkdir -p /tmp/e2e-{args.card_id} && "
        f"(xcrun simctl boot {sim_q} >/dev/null 2>&1 || true) && "
        f"cd {remote_dir} && "
        f"{git_ssh} fetch origin >/dev/null && "
        f"(git checkout {shlex.quote(branch)} >/dev/null || git checkout -b {shlex.quote(branch)} origin/{shlex.quote(branch)} >/dev/null) && "
        f"{git_ssh} pull --ff-only origin {shlex.quote(branch)} >/dev/null && "
        f"CI=1 npx expo run:ios --device {sim_q} --no-bundler > /tmp/e2e-{args.card_id}/build.log 2>&1; "
        f"BUILD_RC=$?; "
        f"if [ $BUILD_RC -ne 0 ] && ! grep -q 'Build Succeeded' /tmp/e2e-{args.card_id}/build.log; then "
        f"  tail -n 40 /tmp/e2e-{args.card_id}/build.log; exit $BUILD_RC; "
        f"fi"
    )
    metro_cmd = (
        f"{mac_env} && cd {remote_dir} && "
        f"if ! lsof -iTCP:8081 -sTCP:LISTEN >/dev/null 2>&1; then "
        f"  python3 -c \"import subprocess; "
        f"f=open('/tmp/e2e-{args.card_id}/metro.log','ab'); "
        f"subprocess.Popen(['npx','expo','start','--dev-client','--port','8081'],"
        f"stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True,close_fds=True)\"; "
        f"  sleep 3; "
        f"fi"
    )

    e2e_prompt = build_e2e_prompt(
        args.card_id,
        branch,
        repo_name,
        ssh_target,
        args.device,
        scenario,
        evidence_dir,
        qa_accounts_path=qa_accounts_path,
        notes_path=notes_path,
        repo_dirs=repo_dirs,
    )
    rt_cfg = cfg["runtimes"][runtime_name]
    cmd = str(rt_cfg.get("cmd") or runtime_name)
    env_overrides = {k: os.path.expanduser(str(v)) for k, v in (rt_cfg.get("env") or {}).items()}
    model_args = ["--model", args.model] if args.model else []
    effort_args = ["--effort", args.effort] if args.effort else []
    add_dir_args: list[str] = []
    for _, d in repo_dirs:
        add_dir_args.extend(["--add-dir", str(d)])

    if runtime_name == "agy" or cmd == "agy":
        agent_argv = (
            [cmd, *model_args, *effort_args, *add_dir_args, "-i", e2e_prompt]
            if args.interactive
            else [cmd, "--dangerously-skip-permissions", *model_args, *effort_args, *add_dir_args, "-p", e2e_prompt]
        )
    elif runtime_name == "opencode" or cmd == "opencode":
        agent_argv = [cmd, str(Path(__file__).resolve().parent.parent)] if args.interactive else [cmd, "run", *model_args, "--auto", e2e_prompt]
    else:
        sep = ["--"] if add_dir_args else []
        agent_argv = (
            [cmd, *model_args, *effort_args, *add_dir_args, *sep, e2e_prompt]
            if args.interactive
            else [cmd, "-p", "--permission-mode", "auto", *model_args, *effort_args, *add_dir_args, *sep, e2e_prompt]
        )

    print(f"[e2e] card={args.card_id} repo={repo_name} simulator='{args.device}' target={ssh_target} runtime={runtime_name}")
    if args.dry_run:
        if not args.skip_build:
            print(f"[dry-run] prep: ssh {ssh_target} {shlex.quote(prep_cmd)}")
        print(f"[dry-run] agent: {' '.join(shlex.quote(a) for a in agent_argv[:-1])} <e2e_prompt>")
        print(f"[dry-run] evidence -> {evidence_dir}")
        return 0

    if not args.skip_build:
        print(f"[e2e] booting simulator '{args.device}', syncing {branch}, and building {repo_name}...")
        prep_proc = _run(["ssh", "-o", "BatchMode=yes", ssh_target, prep_cmd], check=False, capture=False)
        if prep_proc.returncode != 0:
            print(f"[e2e] simulator build failed (exit {prep_proc.returncode})", file=sys.stderr)
            return prep_proc.returncode

    print(f"[e2e] ensuring Metro bundler is running on {ssh_target}:8081...")
    _run(["ssh", "-o", "BatchMode=yes", ssh_target, metro_cmd], check=False, capture=True)
    print(f"[e2e] launching QA agent ({runtime_name}, mode={'interactive' if args.interactive else 'headless'})...")

    evidence_dir.mkdir(parents=True, exist_ok=True)
    if args.interactive:
        proc = _run(agent_argv, cwd=Path(__file__).resolve().parent.parent, env=env_overrides, check=False, capture=False)
        return proc.returncode

    merged_env = os.environ.copy()
    merged_env.update(env_overrides)
    chunks: list[str] = []
    with subprocess.Popen(
        agent_argv,
        cwd=str(Path(__file__).resolve().parent.parent),
        env=merged_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    ) as child:
        assert child.stdout is not None
        for line in child.stdout:
            print(line, end="", flush=True)
            chunks.append(line)
        rc_code = child.wait()

    report_file = batch_dir / "reports" / f"{args.card_id}-e2e.md"
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text(
        f"# Card {args.card_id} E2E Report\n\n- **Repo:** `{repo_name}`\n- **Simulator:** `{args.device}`\n"
        f"- **Runtime:** `{runtime_name}`\n- **Evidence dir:** `{evidence_dir}`\n\n## Output\n\n```\n"
        f"{''.join(chunks).strip()}\n```\n",
        encoding="utf-8",
    )
    print(f"[e2e] report written to {report_file}")
    return rc_code


def _run_e2e_single_with_verdict(
    args: argparse.Namespace,
    cfg: dict[str, Any],
    notes_path: Path,
    report_file: Path,
) -> tuple[int, str, str]:
    """Run one E2E pass and extract (rc, verdict, failed_step) from report/notes."""
    rc_code = _cmd_e2e_once(args, cfg)
    text = ""
    if notes_path.exists():
        text += notes_path.read_text(encoding="utf-8", errors="replace") + "\n"
    if report_file.exists():
        text += report_file.read_text(encoding="utf-8", errors="replace")
    verdict, failed_step = parse_e2e_verdict(text)
    return rc_code, verdict, failed_step


def cmd_e2e(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    """Run mobile E2E QA with optional convergent self-healing loop (--max-heal N)."""
    max_heal = getattr(args, "max_heal", 0) or 0
    if args.dry_run:
        return _cmd_e2e_once(args, cfg)
    if max_heal <= 0:
        with simulator_lock(args.device):
            rc_code = _cmd_e2e_once(args, cfg)
            send_notification(
                f"run-card e2e {args.card_id}: {'DONE' if rc_code == 0 else 'EXIT ' + str(rc_code)}",
                f"Simulator '{args.device}' finished.",
            )
            return rc_code

    project_key, project_cfg, batch_dir, _, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project
    )
    branch_prefix = (project_cfg.get("branch_prefix") or "").strip()
    notes_path = batch_dir / "reports" / f"{args.card_id}-notes.md"
    report_file = batch_dir / "reports" / f"{args.card_id}-e2e.md"

    mac_cfg = cfg.get("mac_builder") or {}
    ssh_target = f"{mac_cfg.get('user')}@{args.host or mac_cfg.get('host')}"
    mac_env = 'export LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8 PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"'

    prev_failed_step: str | None = None
    with simulator_lock(args.device):
        for attempt in range(max_heal + 1):
            if attempt > 0:
                print(f"\n[heal] E2E retry {attempt}/{max_heal} for card {args.card_id}...")
            run_args = argparse.Namespace(**vars(args))
            if attempt > 0:
                run_args.skip_build = True
            rc_code, verdict, failed_step = _run_e2e_single_with_verdict(run_args, cfg, notes_path, report_file)
            action, reason = decide_heal_action(verdict, failed_step, prev_failed_step, attempt, max_heal)
            print(f"[heal] attempt={attempt} verdict={verdict} failed_step='{failed_step or 'none'}' -> {action} ({reason})")

            if action == "done":
                send_notification(
                    f"run-card e2e {args.card_id}: PASS",
                    f"Passed on attempt {attempt} (`{args.device}`). Ready for `!ship {args.card_id}`.",
                    project=project_key,
                )
                return 0
            if action == "stop":
                send_notification(
                    f"run-card e2e {args.card_id}: {verdict}",
                    f"Stopped: {reason}. Notes: `{notes_path}`",
                    project=project_key,
                )
                return rc_code if rc_code != 0 else 1

            if action == "heal_env":
                _run(["ssh", "-o", "BatchMode=yes", ssh_target, f"{mac_env} && pkill -f 'expo start' || true"], check=False, capture=True)
                continue

            if action == "heal_product":
                prev_failed_step = failed_step or prev_failed_step
                wts = [worktree_path(cfg, branch, r["name"]) for r in target_repos]
                before_shas = {
                    r["name"]: _git(wt if wt.exists() else Path(r["path"]), "rev-parse", "HEAD", check=False).stdout.strip()
                    for r, wt in zip(target_repos, wts)
                }
                fix_feedback = (
                    f"Self-heal round {attempt + 1}/{max_heal} after E2E FAIL_PRODUCT "
                    f"(failed step: {failed_step or 'see notes'}). "
                    f"Read {notes_path} for the exact E2E failure, fix the root cause without modifying RED test files, "
                    f"run repo checks, and commit cleanly."
                )
                fix_args = argparse.Namespace(
                    card_id=args.card_id,
                    feedback=fix_feedback,
                    project=args.project,
                    repos=None,
                    runtime=args.runtime,
                    model=args.model,
                    effort=args.effort,
                    interactive=args.interactive,
                    herdr=False,
                    no_push=False,
                    dry_run=False,
                )
                rc_fix = cmd_fix(fix_args, cfg)
                if rc_fix != 0:
                    print(f"[heal] fix exited with code {rc_fix}; stopping self-heal.", file=sys.stderr)
                    send_notification(f"run-card e2e {args.card_id}: HEAL STOPPED", f"fix exited {rc_fix}.", project=project_key)
                    return rc_fix

                progressed = False
                for r, wt in zip(target_repos, wts):
                    gdir = wt if wt.exists() else Path(r["path"])
                    after_sha = _git(gdir, "rev-parse", "HEAD", check=False).stdout.strip()
                    if after_sha and after_sha != before_shas.get(r["name"]):
                        progressed = True
                    gate = check_worktree_gate(r["name"], gdir, card_id=args.card_id, branch_prefix=branch_prefix)
                    if gate.modified_red_files:
                        print(f"[heal] aborted: fix modified RED test files in {r['name']}: {gate.modified_red_files}", file=sys.stderr)
                        send_notification(
                            f"run-card e2e {args.card_id}: RED TAMPERED",
                            f"fix modified RED files in {r['name']}.",
                            project=project_key,
                        )
                        return 1

                if not progressed:
                    print("[heal] aborted: fix produced no new commits (no convergence).", file=sys.stderr)
                    send_notification(f"run-card e2e {args.card_id}: NO PROGRESS", "fix produced no new commits.", project=project_key)
                    return 1

                mac_repos = mac_cfg.get("repos") or {}
                sel_repo = resolve_ios_repos(mac_repos, [r["name"] for r in target_repos], args.repo)[0]
                remote_dir = mac_repos[sel_repo]
                git_ssh = "git -c url.git@github.com:.insteadOf=https://github.com/"
                _run(
                    ["ssh", "-o", "BatchMode=yes", ssh_target, f"{mac_env} && cd {remote_dir} && {git_ssh} pull --ff-only origin {shlex.quote(branch)}"],
                    check=False,
                    capture=True,
                )

    return 1


def _try_find_prompt(prompts_root: Path, card_id: str, role: str, project: str | None) -> tuple[Path, Path] | None:
    try:
        return find_card_prompt(prompts_root, card_id, role=role, project=project)
    except CardError:
        return None


def _run_dev_smoke(cfg: dict[str, Any], target_repos: list[dict[str, Any]]) -> None:
    """Post-merge sanity check on updated integration branches across touched repos."""
    print("\n[smoke] Post-merge integration branch status:")
    for repo_cfg in target_repos:
        repo_path = Path(repo_cfg["path"])
        integration = repo_cfg["integration_branch"]
        cur = _git(repo_path, "branch", "--show-current", check=False).stdout.strip()
        dirty = _git(repo_path, "status", "--porcelain", check=False).stdout.strip()
        head = _git(repo_path, "log", "-n", "3", "--oneline", f"origin/{integration}", check=False).stdout.strip()
        print(f"  - {repo_cfg['name']} (branch={cur}, dirty={'yes' if dirty else 'no'}):")
        for line in head.splitlines():
            print(f"      {line}")


def cmd_go(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    """Single-terminal end-to-end card orchestrator: (task-prompt) -> plan -> build -> e2e/fix/ios -> ship -> dev smoke."""
    prompts_root = Path(cfg["prompts_root"])
    found = _try_find_prompt(prompts_root, args.card_id, role="any", project=args.project)

    if not found:
        print(f"[go] no prompt found for card {args.card_id} under {prompts_root}; launching task-prompt first...")
        tp_rt = args.plan_runtime
        if tp_rt not in cfg.get("runtimes", {}):
            raise CardError(f"Unknown runtime '{tp_rt}'")
        rt_cfg = cfg["runtimes"][tp_rt]
        cmd = str(rt_cfg.get("cmd") or tp_rt)
        env_overrides = {k: os.path.expanduser(str(v)) for k, v in (rt_cfg.get("env") or {}).items()}
        tp_prompt = (
            f"Run the task-prompt skill for Odoo card {args.card_id}. "
            f"Download any Odoo attachments with _workflow/fetch_attachments.py into assets/."
        )
        tp_argv = [cmd, tp_prompt] if cmd == "claude" else [cmd, "-i", tp_prompt]
        if args.dry_run:
            print(f"[dry-run] task-prompt: {' '.join(shlex.quote(a) for a in tp_argv)}")
            return 0
        tp_proc = _run(tp_argv, cwd=Path(__file__).resolve().parent.parent, env=env_overrides, check=False, capture=False)
        if tp_proc.returncode != 0:
            return tp_proc.returncode
        found = _try_find_prompt(prompts_root, args.card_id, role="any", project=args.project)
        if not found:
            raise CardError(f"task-prompt finished but no prompt file for card {args.card_id} was found under {prompts_root}")

    # Detect whether this card is Planner+Builder (M/L/SDD) or Single-prompt (XS/S).
    batch_dir, _ = found
    planner_hit = _try_find_prompt(prompts_root, args.card_id, role="planner", project=args.project)
    is_two_phase = planner_hit is not None and planner_hit[1].name.endswith("-planner.md")
    decision_path = batch_dir / "decisions" / f"{args.card_id}.md"

    # Step 1: Plan (only for two-phase cards; auto-skips if decisions/<id>.md already exists and user confirms).
    if is_two_phase:
        run_plan = True
        if decision_path.exists() and not args.dry_run:
            if args.auto:
                run_plan = False
                print(f"[go] {decision_path} already exists; skipping planner.")
            else:
                ans = input(f"[go] {decision_path} already exists. Re-run planner? [y/N]: ").strip().lower()
                run_plan = ans in ("y", "yes")
        if run_plan:
            plan_args = argparse.Namespace(
                card_id=args.card_id,
                project=args.project,
                runtime=args.plan_runtime,
                model=args.plan_model,
                effort=args.plan_effort,
                repos=args.repos,
                herdr=args.herdr,
                dry_run=args.dry_run,
            )
            rc_plan = cmd_plan(plan_args, cfg)
            if rc_plan != 0:
                return rc_plan
            if not args.dry_run and not decision_path.exists():
                print(f"[go] stopped: {decision_path} was not created during planning.", file=sys.stderr)
                return 1
    else:
        print(f"[go] card {args.card_id} is a single-prompt card (XS/S); going straight to build.")

    if not args.dry_run and not args.auto:
        ans = input(f"[go] Launch builder for card {args.card_id} ({args.build_runtime})? [Y/n]: ").strip().lower()
        if ans in ("n", "no"):
            print(f"[go] paused before build. Run `run-card build {args.card_id}` when ready.")
            return 0

    # Step 2: Build (interactive TUI by default in `go` unless --headless) + Quality Gate + Draft PR.
    interactive_mode = not args.headless
    build_args = argparse.Namespace(
        card_id=args.card_id,
        project=args.project,
        runtime=args.build_runtime,
        model=args.build_model,
        effort=args.build_effort,
        interactive=interactive_mode,
        no_pr=args.no_pr,
        dry_run=args.dry_run,
    )
    rc_build = cmd_build(build_args, cfg)
    if rc_build != 0 and not args.dry_run:
        print(f"[go] build exited with code {rc_build} (you can still fix/pr/e2e below).")

    # Resolve target repos and any mobile repos for multi-repo E2E.
    _, _, _, _, _, _, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project, repos_arg=args.repos
    )
    mac_repos = (cfg.get("mac_builder") or {}).get("repos") or {}
    mobile_repos = [r["name"] for r in target_repos if r["name"] in mac_repos]
    e2e_rt = args.e2e_runtime or args.build_runtime
    e2e_model = args.e2e_model or args.build_model
    e2e_effort = args.e2e_effort or args.build_effort

    def _run_all_e2e(skip_build: bool = False) -> int:
        if not mobile_repos:
            print(f"[go] card {args.card_id} touches no mobile repos; skipping mobile E2E.")
            return 0
        if not extract_e2e_scenario(decision_path):
            print(f"[go] no `## E2E scenario` in {decision_path}; skipping mobile E2E.")
            return 0
        for m_repo in mobile_repos:
            e2e_args = argparse.Namespace(
                card_id=args.card_id,
                project=args.project,
                repo=m_repo,
                host=None,
                device=args.device,
                runtime=e2e_rt,
                model=e2e_model,
                effort=e2e_effort,
                scenario=None,
                skip_build=skip_build,
                interactive=interactive_mode,
                max_heal=args.max_heal,
                dry_run=args.dry_run,
            )
            rc_e = cmd_e2e(e2e_args, cfg)
            if rc_e != 0:
                return rc_e
        return 0

    # Step 3: Optional automated mobile E2E for every mobile repo touched by the card.
    if args.with_e2e:
        _run_all_e2e(skip_build=False)

    if args.dry_run:
        print(f"[dry-run] interactive lifecycle loop: [f] fix | [e] e2e | [p] pr | [i] ios | [s] ship + dev smoke | [q] quit")
        return 0

    # Step 4: Single-terminal interactive loop until shipped or quit (zero LLM tokens).
    while True:
        choice = input(
            f"\n[go {args.card_id}] Next? [f] fix | [e] e2e (sim) | [i] ios (iPhone) | [p] push/PR | [s] ship | [q] quit: "
        ).strip().lower()
        if choice in ("q", "quit", ""):
            print(f"[go] exiting. Resume anytime with `run-card status` or `run-card ship {args.card_id}`.")
            return 0
        if choice == "f":
            fb = input("QA feedback (leave empty for interactive TUI): ").strip() or None
            fix_args = argparse.Namespace(
                card_id=args.card_id,
                feedback=fb,
                project=args.project,
                repos=args.repos,
                runtime=args.build_runtime,
                model=args.build_model,
                effort=args.build_effort,
                interactive=(fb is None) or interactive_mode,
                herdr=args.herdr,
                no_push=False,
                dry_run=False,
            )
            cmd_fix(fix_args, cfg)
        elif choice == "e":
            skip_ans = input("Skip Simulator rebuild (--skip-build)? [Y/n]: ").strip().lower()
            _run_all_e2e(skip_build=skip_ans not in ("n", "no"))
        elif choice == "i":
            ios_args = argparse.Namespace(
                card_id=args.card_id,
                repo=",".join(mobile_repos) if mobile_repos else None,
                host=None,
                force_native=False,
                no_launch=False,
                inline=False,
                dry_run=False,
            )
            cmd_ios(ios_args, cfg)
        elif choice == "p":
            pr_args = argparse.Namespace(
                card_id=args.card_id,
                project=args.project,
                repos=args.repos,
                ready=False,
                dry_run=False,
            )
            cmd_pr(pr_args, cfg)
        elif choice == "s":
            ship_args = argparse.Namespace(
                card_id=args.card_id,
                project=args.project,
                repos=args.repos,
                stage="In Review",
                note=None,
                skip_checks=False,
                allow_no_pr=False,
                no_odoo=False,
                no_engram=False,
                keep_worktrees=False,
                yes=False,
                dry_run=False,
            )
            rc_ship = cmd_ship(ship_args, cfg)
            if rc_ship == 0:
                smoke_ans = input("[go] Card shipped! Run post-merge smoke check on integration branch? [Y/n]: ").strip().lower()
                if smoke_ans not in ("n", "no"):
                    _run_dev_smoke(cfg, target_repos)
                print(f"[go] card {args.card_id} lifecycle complete.")
                return 0
        else:
            print("Choose one of: f, e, i, p, s, q")


def cmd_pr(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    """Push existing card branch(es) and open Draft PR(s) without re-running the builder."""
    _, project_cfg, _, prompt_path, _, branch, target_repos = resolve_card_branch_and_repos(
        cfg, args.card_id, role="any", project_arg=args.project, repos_arg=args.repos
    )
    branch_prefix = (project_cfg.get("branch_prefix") or "").strip()
    slug = derive_slug_from_prompt(prompt_path, args.card_id)
    pr_title = f"{branch_prefix}-{args.card_id}: {slug}" if branch_prefix else f"{args.card_id}: {slug}"

    for repo_cfg in target_repos:
        repo_path = Path(repo_cfg["path"])
        wt = worktree_path(cfg, branch, repo_cfg["name"])
        git_dir = wt if (wt.exists() and (wt / ".git").exists()) else repo_path

        # Verify the branch actually exists in this repo before pushing.
        ref = _git(git_dir, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False)
        if ref.returncode != 0:
            print(f"[pr] {repo_cfg['name']}: branch {branch} not found locally; skipping.")
            continue

        if args.dry_run:
            print(f"[dry-run] git -C {git_dir} push -u origin {branch}")
            print(f"[dry-run] gh pr create --draft --base {repo_cfg['pr_target']} --head {branch} --title {shlex.quote(pr_title)}")
            continue

        push = _git(git_dir, "push", "-u", "origin", branch, check=False)
        if push.returncode != 0:
            print(f"[pr] {repo_cfg['name']}: push failed: {push.stderr.strip()}", file=sys.stderr)
            return push.returncode
        print(f"[pr] {repo_cfg['name']}: pushed {branch}")

        existing = _run(["gh", "pr", "view", branch, "--json", "url"], cwd=git_dir, check=False)
        if existing.returncode == 0 and existing.stdout.strip():
            print(f"[pr] {repo_cfg['name']}: PR already exists ({existing.stdout.strip()})")
            continue

        pr_body = f"Card `{args.card_id}` (`{branch}`).\n"
        create_args = [
            "gh", "pr", "create",
            "--base", repo_cfg["pr_target"],
            "--head", branch,
            "--title", pr_title,
            "--body", pr_body,
        ]
        if not args.ready:
            create_args.insert(3, "--draft")
        pr_proc = _run(create_args, cwd=git_dir, check=False)
        if pr_proc.returncode != 0:
            print(f"[pr] {repo_cfg['name']}: failed: {pr_proc.stderr.strip()}", file=sys.stderr)
            return pr_proc.returncode
        print(f"[pr] {repo_cfg['name']}: created {pr_proc.stdout.strip()}")

    return 0


def cmd_clean(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    branch, _ = _find_branch_for_card(cfg, args.card_id)
    branch_dir = Path(cfg["worktrees_root"]) / branch
    if not branch_dir.exists():
        print(f"[clean] nothing to remove at {branch_dir}")
        return 0

    all_repos = {
        r["name"]: Path(r["path"])
        for proj in cfg["projects"].values()
        for r in proj["repos"]
    }

    for wt in sorted(branch_dir.iterdir()):
        if not wt.is_dir():
            continue
        main_repo = all_repos.get(wt.name)
        if not main_repo:
            print(f"[clean] skipping unknown repo folder {wt}")
            continue
        rm_args = ["worktree", "remove"]
        if args.force:
            rm_args.append("--force")
        rm_args.append(str(wt))
        if args.dry_run:
            print(f"[dry-run] git -C {main_repo} {' '.join(rm_args)}")
            print(f"[dry-run] git -C {main_repo} worktree prune")
            continue
        # Remove hydrated venv junctions safely (rmdir removes the link only, never the target venv).
        for rel_venv in ("env", "venv", "backend-django/venv"):
            link = wt / rel_venv
            if link.exists():
                if os.name == "nt":
                    _run(["cmd", "/c", "rmdir", str(link)], check=False)
                elif link.is_symlink():
                    link.unlink()
        rm_proc = _git(main_repo, *rm_args, check=False)
        _git(main_repo, "worktree", "prune", check=False)
        if rm_proc.returncode == 0:
            print(f"[clean] removed {wt}")
        else:
            err = (rm_proc.stderr or rm_proc.stdout).strip()
            print(
                f"[clean] warning: could not fully remove {wt} (git exit {rm_proc.returncode}: {err or 'likely locked node_modules or open terminal'}). "
                f"Git metadata pruned; delete folder manually once terminals close.",
                file=sys.stderr,
            )

    if not args.dry_run and branch_dir.exists() and not any(branch_dir.iterdir()):
        branch_dir.rmdir()
        print(f"[clean] removed empty folder {branch_dir}")
    return 0


# ----------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run-card", description="Run planner/builder cards in isolated worktrees.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="Path to projects.yaml")
    sub = parser.add_subparsers(dest="command", required=True)

    p_go = sub.add_parser("go", help="Single-terminal end-to-end card orchestrator: (task-prompt) -> plan -> build -> e2e/fix/ios -> ship -> dev smoke.")
    p_go.add_argument("card_id")
    p_go.add_argument("--project", choices=["reckn", "nomina", "buyer"])
    p_go.add_argument("--repos", help="Comma-separated repo names")
    p_go.add_argument("--plan-runtime", default="claude-max", choices=["claude-max", "claude-pro", "agy", "opencode"])
    p_go.add_argument("--plan-model", help="Model override for planner")
    p_go.add_argument("--plan-effort", choices=["low", "medium", "high", "xhigh", "max"])
    p_go.add_argument("--build-runtime", default="claude-max", choices=["agy", "opencode", "claude-max", "claude-pro"])
    p_go.add_argument("--build-model", help="Model override for builder")
    p_go.add_argument("--build-effort", choices=["low", "medium", "high", "xhigh", "max"])
    p_go.add_argument("--e2e-runtime", choices=["agy", "opencode", "claude-max", "claude-pro"], help="Runtime override for E2E (defaults to --build-runtime)")
    p_go.add_argument("--e2e-model", help="Model override for E2E (defaults to --build-model)")
    p_go.add_argument("--e2e-effort", choices=["low", "medium", "high", "xhigh", "max"], help="Effort override for E2E")
    p_go.add_argument("--headless", action="store_true", help="Run builder and E2E headless instead of interactive TUI")
    p_go.add_argument("--auto", action="store_true", help="Do not pause between plan and build")
    p_go.add_argument("--with-e2e", action="store_true", help="Run automated Mac Simulator E2E after build")
    p_go.add_argument("--max-heal", type=int, default=2, help="Max convergent e2e->fix self-heal rounds (default: 2, 0 to disable)")
    p_go.add_argument("--device", default="iPhone 16 Pro", help="iOS Simulator name for --with-e2e")
    p_go.add_argument("--herdr", action="store_true")
    p_go.add_argument("--no-pr", action="store_true")
    p_go.add_argument("--dry-run", action="store_true")

    p_e2e = sub.add_parser("e2e", help="Run automated mobile E2E QA via agent-device on the Mac iOS Simulator.")
    p_e2e.add_argument("card_id")
    p_e2e.add_argument("--project", choices=["reckn", "nomina", "buyer"])
    p_e2e.add_argument("--repo", help="Mobile repo (customer-expo, reckn-host-app, 888buyer-frontend)")
    p_e2e.add_argument("--host", help="Override Mac host/IP")
    p_e2e.add_argument("--device", default="iPhone 16 Pro", help="iOS Simulator device name (default: iPhone 16 Pro)")
    p_e2e.add_argument("--runtime", default="agy", choices=["agy", "claude-max", "claude-pro", "opencode"])
    p_e2e.add_argument("--model", help="Override model for QA agent")
    p_e2e.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"])
    p_e2e.add_argument("--scenario", help="Override E2E scenario instead of reading decisions/<id>.md")
    p_e2e.add_argument("--skip-build", action="store_true", help="Skip Simulator sync/build (app already running)")
    p_e2e.add_argument("--max-heal", type=int, default=0, help="Max convergent e2e->fix self-heal rounds (default: 0)")
    p_e2e.add_argument("--interactive", action="store_true", help="Run QA agent in interactive TUI")
    p_e2e.add_argument("--dry-run", action="store_true")

    p_plan = sub.add_parser("plan", help="Prepare worktree(s) and launch interactive planner.")
    p_plan.add_argument("card_id")
    p_plan.add_argument("--project", choices=["reckn", "nomina", "buyer"])
    p_plan.add_argument("--runtime", default="claude-max", choices=["claude-max", "claude-pro", "agy", "opencode"])
    p_plan.add_argument("--model", help="Override model (e.g. opus, sonnet, or provider/model#variant for opencode)")
    p_plan.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], help="Reasoning effort (claude/agy)")
    p_plan.add_argument("--repos", help="Comma-separated repo names")
    p_plan.add_argument("--herdr", action="store_true", help="Launch via herdr if available")
    p_plan.add_argument("--dry-run", action="store_true")

    p_build = sub.add_parser("build", help="Run builder, enforce quality gate, write report, open Draft PR.")
    p_build.add_argument("card_id")
    p_build.add_argument("--project", choices=["reckn", "nomina", "buyer"])
    p_build.add_argument("--runtime", default="agy", choices=["agy", "opencode", "claude-max", "claude-pro"])
    p_build.add_argument("--model", help="Override model (e.g. sonnet, opus, or provider/model#variant for opencode)")
    p_build.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], help="Reasoning effort (claude/agy)")
    p_build.add_argument("--interactive", action="store_true")
    p_build.add_argument("--no-pr", action="store_true")
    p_build.add_argument("--dry-run", action="store_true")

    p_check = sub.add_parser("check", help="Run the quality gate read-only.")
    p_check.add_argument("card_id")
    p_check.add_argument("--project", choices=["reckn", "nomina", "buyer"])

    p_ios = sub.add_parser("ios", help="Sync branch on Mac builder and run minimal iOS build action.")
    p_ios.add_argument("card_id")
    p_ios.add_argument("--repo", help="Comma-separated mobile repo(s): customer-expo, reckn-host-app, 888buyer-frontend")
    p_ios.add_argument("--host", help="Override Mac host/IP")
    p_ios.add_argument("--force-native", action="store_true")
    p_ios.add_argument("--no-launch", action="store_true", help="Skip interactive `pnpm ios` (sync/install/prebuild only)")
    p_ios.add_argument("--inline", action="store_true", help="Run in current terminal instead of opening Windows Terminal tab(s)")
    p_ios.add_argument("--dry-run", action="store_true")

    p_dev = sub.add_parser("dev", help="Start local Docker + Windows Terminal tabs for selected services.")
    p_dev.add_argument("project", choices=["reckn", "nomina", "buyer"])
    p_dev.add_argument(
        "--only",
        help="Comma-separated services or aliases (e.g. reckn: api,worker,beat,dashboard,backend,all; nomina: backend,frontend,all; buyer: backend,web,all)",
    )
    p_dev.add_argument("--card", help="Optional card ID to run from its worktree when present")
    p_dev.add_argument("--port", type=int, help="Override Django runserver port (e.g. 8001 for parallel cards)")
    p_dev.add_argument("--migrate", action="store_true", help="Run manage.py migrate before runserver")
    p_dev.add_argument("--no-docker", action="store_true", help="Skip docker compose up -d")
    p_dev.add_argument("--dry-run", action="store_true")

    p_fix = sub.add_parser("fix", help="Iterate on QA feedback in the card worktree and push updates to the Draft PR.")
    p_fix.add_argument("card_id")
    p_fix.add_argument("feedback", nargs="?", help="Optional QA feedback (omit to open an interactive session)")
    p_fix.add_argument("--project", choices=["reckn", "nomina", "buyer"])
    p_fix.add_argument("--repos", help="Comma-separated repo names")
    p_fix.add_argument("--runtime", default="agy", choices=["agy", "claude-max", "claude-pro", "opencode"])
    p_fix.add_argument("--model", help="Override model (e.g. sonnet, opus, or provider/model#variant for opencode)")
    p_fix.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], help="Reasoning effort (claude/agy)")
    p_fix.add_argument("--interactive", action="store_true", help="Force interactive session even with feedback")
    p_fix.add_argument("--herdr", action="store_true", help="Launch via herdr if available")
    p_fix.add_argument("--no-push", action="store_true", help="Do not auto-push after headless fix")
    p_fix.add_argument("--dry-run", action="store_true")

    p_pr = sub.add_parser("pr", help="Push existing card branch(es) and open Draft PR(s) without re-running builder.")
    p_pr.add_argument("card_id")
    p_pr.add_argument("--project", choices=["reckn", "nomina", "buyer"])
    p_pr.add_argument("--repos", help="Comma-separated repo names")
    p_pr.add_argument("--ready", action="store_true", help="Open PRs as ready instead of Draft")
    p_pr.add_argument("--dry-run", action="store_true")

    p_ship = sub.add_parser("ship", help="Verify PR checks, merge PRs, pull local integration, update Odoo, save Engram, clean worktrees.")
    p_ship.add_argument("card_id")
    p_ship.add_argument("--project", choices=["reckn", "nomina", "buyer"])
    p_ship.add_argument("--repos", help="Comma-separated repo names")
    p_ship.add_argument("--stage", default="In Review", help="Target Odoo stage (default: In Review)")
    p_ship.add_argument("--note", help="Override Odoo chatter note text")
    p_ship.add_argument("--skip-checks", action="store_true", help="Allow merge even if checks are pending/failing")
    p_ship.add_argument("--allow-no-pr", action="store_true", help="Allow shipping even if no PRs exist for the branch")
    p_ship.add_argument("--no-odoo", action="store_true", help="Skip Odoo chatter + stage move")
    p_ship.add_argument("--no-engram", action="store_true", help="Skip Engram save")
    p_ship.add_argument("--keep-worktrees", action="store_true", help="Do not clean worktrees after shipping")
    p_ship.add_argument("--yes", action="store_true", help="Skip interactive confirmation prompt")
    p_ship.add_argument("--dry-run", action="store_true")

    p_status = sub.add_parser("status", help="Show a live table of active worktrees, commits ahead, PRs, and CI checks.")
    p_status.add_argument("--no-pr", action="store_true", help="Skip GitHub PR/check lookups (local git only)")

    p_rel = sub.add_parser("release-check", help="Run read-only Reck'N release preflight (staging or prod).")
    p_rel.add_argument("--target", default="staging", choices=["staging", "prod"])
    p_rel.add_argument("--no-fetch", action="store_true")

    p_clean = sub.add_parser("clean", help="Remove card worktree(s) and prune repos.")
    p_clean.add_argument("card_id")
    p_clean.add_argument("--force", action="store_true")
    p_clean.add_argument("--dry-run", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    handlers = {
        "go": cmd_go,
        "e2e": cmd_e2e,
        "plan": cmd_plan,
        "build": cmd_build,
        "fix": cmd_fix,
        "check": cmd_check,
        "ios": cmd_ios,
        "dev": cmd_dev,
        "pr": cmd_pr,
        "ship": cmd_ship,
        "status": cmd_status,
        "clean": cmd_clean,
    }
    if args.command == "release-check":
        import release_check  # local sibling module

        rc_argv = ["--target", args.target, "--config", str(args.config)]
        if args.no_fetch:
            rc_argv.append("--no-fetch")
        return release_check.main(rc_argv)
    try:
        return handlers[args.command](args, cfg)
    except CardError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
