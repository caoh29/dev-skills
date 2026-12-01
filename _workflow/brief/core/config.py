"""Pure configuration, wiki path, and Odoo URL helpers."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from brief.constants import DEFAULT_CONFIG, DEFAULT_WIKI_ROOT, ODOO_URL, TASK_ACTION


def load_config(path: Path | str = DEFAULT_CONFIG) -> dict[str, Any]:
    """Load `projects.yaml` configuration."""
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def wiki_root(cfg: dict[str, Any]) -> Path:
    """Resolve llm-wiki root from `LLM_WIKI` env var or config default."""
    env = os.environ.get("LLM_WIKI")
    if env:
        return Path(env)
    return Path(cfg.get("wiki_root_default", DEFAULT_WIKI_ROOT))


def task_url(project_id: int, task_id: int) -> str:
    """Build the Odoo web URL for a task on a project board."""
    return f"{ODOO_URL}/odoo/action-{TASK_ACTION}/{project_id}/tasks/{task_id}"
