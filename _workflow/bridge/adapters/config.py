"""Loader for local gitignored Discord bot configuration."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bridge.constants import DEFAULT_CONFIG, REQUIRED_CONFIG_KEYS


def load_bot_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    """Load and validate `state/discord.local.json`."""
    if not path.is_file():
        raise RuntimeError(
            f"Missing {path}. Create it locally (gitignored) with bot_token, allowed_user_id, and channels."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in REQUIRED_CONFIG_KEYS:
        if not data.get(key):
            raise RuntimeError(f"Missing required key '{key}' in {path}")
    return data
