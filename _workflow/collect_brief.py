#!/usr/bin/env python3
"""Thin CLI entrypoint and compatibility facade for the `brief` package."""
from __future__ import annotations

import sys

from brief.adapters.git_gh import GhCLI, GitCLI
from brief.adapters.odoo_fathom import FathomAdapter, OdooAdapter, default_sources
from brief.constants import (
    DEFAULT_CONFIG,
    DEFAULT_STATE,
    MAX_COMMITS,
    MAX_MEETINGS,
    MAX_PER_STAGE,
    MAX_PRS,
    MAX_UNASSIGNED,
    ODOO_URL,
    TASK_ACTION,
    SourceUnavailable,
    Sources,
)
from brief.core.config import load_config, task_url, wiki_root
from brief.core.time_window import last_week_range, resolve_since, this_week_start
from brief.runner import build_brief, main

__all__ = [
    "DEFAULT_CONFIG",
    "DEFAULT_STATE",
    "FathomAdapter",
    "GhCLI",
    "GitCLI",
    "MAX_COMMITS",
    "MAX_MEETINGS",
    "MAX_PER_STAGE",
    "MAX_PRS",
    "MAX_UNASSIGNED",
    "ODOO_URL",
    "OdooAdapter",
    "SourceUnavailable",
    "Sources",
    "TASK_ACTION",
    "build_brief",
    "default_sources",
    "last_week_range",
    "load_config",
    "main",
    "resolve_since",
    "task_url",
    "this_week_start",
    "wiki_root",
]

if __name__ == "__main__":
    sys.exit(main())
