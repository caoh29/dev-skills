"""Agent runtime argv/env builders (claude, agy, opencode, herdr) and execution helpers."""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from runcard.constants import CardError, REPO_ROOT
from runcard.core.prompts import build_fix_prompt


def expand_runtime_env(runtime_cfg: dict[str, Any]) -> dict[str, str]:
    raw_env = runtime_cfg.get("env") or {}
    return {k: os.path.expanduser(str(v)) for k, v in raw_env.items()}


def build_agent_argv(
    runtime_name: str,
    runtime_cfg: dict[str, Any],
    prompt_arg: str,
    primary_dir: Path,
    extra_dirs: list[Path],
    interactive: bool,
    *,
    opencode_file: Path | None = None,
    opencode_note: str | None = None,
    use_herdr: bool = False,
    herdr_available: bool | None = None,
    model: str | None = None,
    effort: str | None = None,
    strict_runtime: bool = True,
) -> tuple[list[str], dict[str, str]]:
    """Build (argv, env_overrides) for agy, opencode, or claude (with optional herdr wrapper)."""
    cmd = str(runtime_cfg.get("cmd") or runtime_name)
    env_overrides = expand_runtime_env(runtime_cfg)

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
        elif opencode_file is not None:
            argv = [cmd, "run", *model_args, "--file", str(opencode_file), "--auto"]
            if opencode_note:
                argv.append(opencode_note)
        else:
            argv = [cmd, "run", *model_args, "--auto", prompt_arg]
    elif not strict_runtime or runtime_name in ("claude-max", "claude-pro") or cmd == "claude":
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
    """Build (argv, env_overrides) for a configured planner/builder runtime."""
    prompt_arg = f"Read and follow all instructions in {prompt_file}."
    if resume_note:
        prompt_arg = f"{prompt_arg}\n\n{resume_note}"
    return build_agent_argv(
        runtime_name=runtime_name,
        runtime_cfg=runtime_cfg,
        prompt_arg=prompt_arg,
        primary_dir=primary_dir,
        extra_dirs=extra_dirs,
        interactive=interactive,
        opencode_file=prompt_file,
        opencode_note=resume_note,
        use_herdr=use_herdr,
        herdr_available=herdr_available,
        model=model,
        effort=effort,
    )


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
    prompt_arg = build_fix_prompt(branch, decision_path, feedback, notes_path=notes_path)
    return build_agent_argv(
        runtime_name=runtime_name,
        runtime_cfg=runtime_cfg,
        prompt_arg=prompt_arg,
        primary_dir=primary_dir,
        extra_dirs=extra_dirs,
        interactive=interactive,
        use_herdr=use_herdr,
        herdr_available=herdr_available,
        model=model,
        effort=effort,
    )


def build_e2e_command(
    runtime_name: str,
    runtime_cfg: dict[str, Any],
    prompt_file: Path,
    repo_dirs: list[tuple[str, Path]],
    interactive: bool,
    *,
    model: str | None = None,
    effort: str | None = None,
) -> tuple[list[str], dict[str, str]]:
    """Build (argv, env_overrides) for an E2E QA agent reading instructions from prompt_file."""
    prompt_arg = f"Read and follow all instructions in {prompt_file}."
    return build_agent_argv(
        runtime_name=runtime_name,
        runtime_cfg=runtime_cfg,
        prompt_arg=prompt_arg,
        primary_dir=REPO_ROOT,
        extra_dirs=[d for _, d in repo_dirs],
        interactive=interactive,
        opencode_file=prompt_file,
        model=model,
        effort=effort,
        strict_runtime=False,
    )
