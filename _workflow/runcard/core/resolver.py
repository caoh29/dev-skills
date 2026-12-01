"""Pure card prompt, branch, and target repository resolution."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from runcard.constants import CardError, DATE_RE
from runcard.core.config import infer_project
from runcard.core.documents import parse_decision_file


def _batch_sort_key(batch_dir: Path, prompt_path: Path) -> tuple[str, float, str]:
    m = DATE_RE.search(batch_dir.name)
    date_part = m.group(1) if m else ""
    try:
        mtime = prompt_path.stat().st_mtime
    except OSError:
        mtime = 0.0
    return (date_part, mtime, batch_dir.name)


def _match_batch_prompts(batch_dir: Path, token: str, role: str) -> list[Path]:
    role_matches: list[Path] = []
    fallback_matches: list[Path] = []
    for p in batch_dir.iterdir():
        if not p.is_file() or p.suffix != ".md" or token not in p.name:
            continue
        if role == "planner":
            if p.name.endswith("-planner.md"):
                role_matches.append(p)
            elif not p.name.endswith("-builder.md"):
                fallback_matches.append(p)
        elif role == "builder":
            if p.name.endswith("-builder.md"):
                role_matches.append(p)
            elif not p.name.endswith("-planner.md"):
                fallback_matches.append(p)
        else:
            role_matches.append(p)
    return role_matches or fallback_matches


def find_card_prompt(
    prompts_root: Path,
    card_id: str,
    role: str = "any",
    project: str | None = None,
) -> tuple[Path, Path]:
    """Find the newest matching prompt for card_id under prompts_root.

    role: 'planner', 'builder', or 'any'. Returns (batch_dir, prompt_path).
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
                if infer_project(batch_dir.name) != project:
                    continue
            except CardError:
                continue
        for p in _match_batch_prompts(batch_dir, token, role):
            candidates.append((_batch_sort_key(batch_dir, p), batch_dir, p))

    if not candidates:
        raise CardError(f"No {role} prompt found for card {card_id} under {prompts_root}")

    candidates.sort(key=lambda item: item[0], reverse=True)
    _, best_batch, best_prompt = candidates[0]
    return best_batch, best_prompt


def try_find_prompt(
    prompts_root: Path,
    card_id: str,
    role: str = "any",
    project: str | None = None,
) -> tuple[Path, Path] | None:
    try:
        return find_card_prompt(prompts_root, card_id, role=role, project=project)
    except CardError:
        return None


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


def find_branch_for_card(cfg: dict[str, Any], card_id: str) -> tuple[str, list[str]]:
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
