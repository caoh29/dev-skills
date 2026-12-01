"""Centralized constants, paths, timeouts, markers, and data contracts for brief collection."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

PACKAGE_DIR = Path(__file__).resolve().parent
WORKFLOW_DIR = PACKAGE_DIR.parent
REPO_ROOT = WORKFLOW_DIR.parent

DEFAULT_CONFIG = WORKFLOW_DIR / "projects.yaml"
DEFAULT_STATE = REPO_ROOT / "state"
DEFAULT_WIKI_ROOT = "C:/Users/crono/GIT/appxcale/llm-wiki"
GENERATOR_LABEL = "_workflow/collect_brief.py"

ODOO_URL = "https://odoo.appxcale.com"
TASK_ACTION = 198  # "All Tasks" action; matches llm-wiki odoo.py task_url()
DEFAULT_UNASSIGNED_STAGES: tuple[str, ...] = ("Intake", "Current Sprint")

DEFAULT_SINCE_HOURS = 24
BRIEF_HEADER_SCAN_BYTES = 1024
BRIEF_GLOB_PATTERN = "brief-*.md"
GENERATED_AT_RE = re.compile(r"^generated_at:\s*(\S+)\s*$", re.MULTILINE)

MAX_PER_STAGE = 10
MAX_UNASSIGNED = 12
MAX_COMMITS = 10
MAX_PRS = 10
MAX_MEETINGS = 15

NAME_WIDTH = 80
TITLE_WIDTH = 70
REASON_WIDTH = 200
SHORT_ERROR_WIDTH = 80

CMD_TIMEOUT_SEC = 30
GH_TIMEOUT_SEC = 45
GH_PR_LIMIT = 30


class SourceUnavailable(RuntimeError):
    """A source could not answer. Message is shown to the user, so keep it secret-free."""


@dataclass
class Sources:
    odoo: Callable[[], Any]    # factory: builds an Odoo adapter (may raise)
    git: Any
    gh: Any
    fathom: Callable[[], Any]  # factory: builds a Fathom adapter (may raise)
