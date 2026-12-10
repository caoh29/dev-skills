"""Mechanical architecture guards enforcing CLAUDE.md rules via stdlib ast."""
from __future__ import annotations

import ast
from pathlib import Path

WORKFLOW_DIR = Path(__file__).resolve().parent.parent
PACKAGES = ("runcard", "bridge", "brief")
FACADES = ("run_card.py", "discord_bridge.py", "collect_brief.py")

MAX_MODULE_LINES = 220
MAX_FACADE_LINES = 100

FACADE_MODULES = frozenset({"run_card", "discord_bridge", "collect_brief"})

CORE_FORBIDDEN_ROOTS = frozenset({"subprocess", "urllib", "discord"}) | FACADE_MODULES
CORE_FORBIDDEN_SEGMENTS = frozenset({"adapters", "commands"})
CORE_FORBIDDEN_TARGETS = frozenset({"bridge.app", "bridge.handlers", "brief.runner", "runcard.cli", "runcard.cli_args"})

ADAPTER_FORBIDDEN_ROOTS = FACADE_MODULES
ADAPTER_FORBIDDEN_SEGMENTS = frozenset({"commands"})
ADAPTER_FORBIDDEN_TARGETS = frozenset({"bridge.app", "bridge.handlers", "brief.runner", "runcard.cli", "runcard.cli_args"})


def _iter_package_files(package: str, subdir: str | None = None) -> list[Path]:
    base = WORKFLOW_DIR / package if subdir is None else WORKFLOW_DIR / package / subdir
    if not base.is_dir():
        return []
    return sorted(p for p in base.rglob("*.py") if "__pycache__" not in p.parts)


def _resolve_relative_module(path: Path, level: int, module: str) -> str:
    rel = path.relative_to(WORKFLOW_DIR)
    pkg_parts = list(rel.parent.parts)
    if level > 1:
        pkg_parts = pkg_parts[: max(0, len(pkg_parts) - (level - 1))]
    if module:
        pkg_parts.extend(module.split("."))
    return ".".join(pkg_parts)


def _extract_imports(path: Path) -> list[tuple[int, str]]:
    """Return `(lineno, full_import_target)` pairs for every import in `path`."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            raw_module = node.module or ""
            module = _resolve_relative_module(path, node.level, raw_module) if node.level else raw_module
            if module:
                found.append((node.lineno, module))
            for alias in node.names:
                target = f"{module}.{alias.name}" if module else alias.name
                found.append((node.lineno, target))
    return found


def _matches_forbidden(
    target: str,
    forbidden_roots: frozenset[str],
    forbidden_segments: frozenset[str],
    forbidden_targets: frozenset[str],
) -> bool:
    parts = [p for p in target.split(".") if p]
    if not parts:
        return False
    if parts[0] in forbidden_roots:
        return True
    if any(seg in forbidden_segments for seg in parts):
        return True
    return any(target == item or target.startswith(f"{item}.") for item in forbidden_targets)


def test_package_modules_respect_line_ceiling() -> None:
    violations: list[str] = []
    for pkg in PACKAGES:
        for path in _iter_package_files(pkg):
            count = len(path.read_text(encoding="utf-8").splitlines())
            if count > MAX_MODULE_LINES:
                violations.append(f"{path.relative_to(WORKFLOW_DIR)}: {count} lines (max {MAX_MODULE_LINES})")
    assert not violations, "Modules exceeding line ceiling:\n" + "\n".join(violations)


def test_top_level_facades_stay_thin() -> None:
    violations: list[str] = []
    for name in FACADES:
        path = WORKFLOW_DIR / name
        assert path.is_file(), f"Missing facade: {name}"
        count = len(path.read_text(encoding="utf-8").splitlines())
        if count > MAX_FACADE_LINES:
            violations.append(f"{name}: {count} lines (max {MAX_FACADE_LINES})")
    assert not violations, "Facades exceeding line ceiling:\n" + "\n".join(violations)


def test_core_and_constants_modules_remain_pure() -> None:
    violations: list[str] = []
    for pkg in PACKAGES:
        targets = list(_iter_package_files(pkg, "core"))
        constants_file = WORKFLOW_DIR / pkg / "constants.py"
        if constants_file.is_file():
            targets.append(constants_file)
        for path in targets:
            for lineno, target in _extract_imports(path):
                if _matches_forbidden(
                    target,
                    CORE_FORBIDDEN_ROOTS,
                    CORE_FORBIDDEN_SEGMENTS,
                    CORE_FORBIDDEN_TARGETS,
                ):
                    violations.append(f"{path.relative_to(WORKFLOW_DIR)}:{lineno} imports forbidden '{target}'")
    assert not violations, "Core/constants purity violations:\n" + "\n".join(violations)


def test_adapters_do_not_import_orchestration_or_commands() -> None:
    violations: list[str] = []
    for pkg in PACKAGES:
        for path in _iter_package_files(pkg, "adapters"):
            for lineno, target in _extract_imports(path):
                if _matches_forbidden(
                    target,
                    ADAPTER_FORBIDDEN_ROOTS,
                    ADAPTER_FORBIDDEN_SEGMENTS,
                    ADAPTER_FORBIDDEN_TARGETS,
                ):
                    violations.append(f"{path.relative_to(WORKFLOW_DIR)}:{lineno} imports forbidden '{target}'")
    assert not violations, "Adapter dependency-direction violations:\n" + "\n".join(violations)


def test_workflow_never_sends_automatic_odoo_client_emails() -> None:
    """Guard against calling Odoo ask_followers / mt_comment from automated _workflow code."""
    forbidden = ("ask_followers", "mt_comment")
    violations: list[str] = []
    for path in sorted(WORKFLOW_DIR.rglob("*.py")):
        if "__pycache__" in path.parts or "tests" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for token in forbidden:
            if token in text:
                violations.append(f"{path.relative_to(WORKFLOW_DIR)} references forbidden '{token}'")
    assert not violations, "Automatic client-email guard violations:\n" + "\n".join(violations)
