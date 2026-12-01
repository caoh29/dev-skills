"""Best-effort push notification adapter (Discord Bot REST API, Discord/Slack webhooks, ntfy.sh)."""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from typing import Any

from runcard.constants import (
    DISCORD_BOT_TIMEOUT_SEC,
    DISCORD_MESSAGE_LIMIT,
    NOTIFY_WEBHOOK_TIMEOUT_SEC,
    REPO_ROOT,
)


def load_discord_bot_config(repo_root: Path | None = None) -> dict[str, Any] | None:
    """Load gitignored state/discord.local.json if present."""
    root = repo_root or REPO_ROOT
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
    root = repo_root or REPO_ROOT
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


def _send_discord_bot(title: str, body: str, project: str | None, repo_root: Path | None) -> bool:
    bot_cfg = load_discord_bot_config(repo_root)
    if not bot_cfg or not bot_cfg.get("bot_token"):
        return False
    channels = bot_cfg.get("channels") or {}
    channel_id = (channels.get(project) if project else None) or bot_cfg.get("default_channel_id")
    if not channel_id:
        return False
    try:
        api_url = f"https://discord.com/api/v10/channels/{channel_id}/messages"
        content = f"**{title}**\n{body}"[:DISCORD_MESSAGE_LIMIT]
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
        with urllib.request.urlopen(req, timeout=DISCORD_BOT_TIMEOUT_SEC):
            return True
    except Exception:
        return False


def send_notification(
    title: str,
    body: str,
    url: str | None = None,
    project: str | None = None,
    repo_root: Path | None = None,
) -> bool:
    """Send a best-effort push notification via Discord Bot REST API (per project), Discord/Slack webhook, or ntfy.sh."""
    if not url and _send_discord_bot(title, body, project, repo_root):
        return True

    target = url or resolve_notify_url(repo_root=repo_root, project=project)
    if not target:
        return False
    try:
        lower = target.lower()
        if "discord.com/api/webhooks" in lower or "discordapp.com/api/webhooks" in lower:
            payload = json.dumps({"content": f"**{title}**\n{body}"[:DISCORD_MESSAGE_LIMIT]}).encode("utf-8")
            req = urllib.request.Request(
                target, data=payload, headers={"Content-Type": "application/json", "User-Agent": "run-card"}
            )
        elif "hooks.slack.com/" in lower:
            payload = json.dumps({"text": f"*{title}*\n{body}"}).encode("utf-8")
            req = urllib.request.Request(target, data=payload, headers={"Content-Type": "application/json"})
        else:
            req = urllib.request.Request(
                target,
                data=body.encode("utf-8"),
                headers={"Title": title, "User-Agent": "run-card"},
            )
        with urllib.request.urlopen(req, timeout=NOTIFY_WEBHOOK_TIMEOUT_SEC):
            return True
    except Exception:
        return False
