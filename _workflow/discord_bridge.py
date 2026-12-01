#!/usr/bin/env python3
"""Single-bot Discord bridge for run-card (1 bot, 1 channel per project).

Strictly locked down to `allowed_user_id` and `channels` configured in gitignored
`state/discord.local.json`:
{
  "bot_token": "...",
  "allowed_user_id": 123456789012345678,
  "default_channel_id": 111111111111111111,
  "channels": {
    "reckn": 111111111111111111,
    "nomina": 222222222222222222,
    "buyer": 333333333333333333
  }
}

Run via:
    uv run --no-project --with discord.py --with pyyaml python _workflow/discord_bridge.py
"""
from __future__ import annotations

import asyncio
import json
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
RUN_CARD_PY = HERE / "run_card.py"
DEFAULT_CONFIG = REPO_ROOT / "state" / "discord.local.json"
SHIP_CONFIRM_TTL_SEC = 300


@dataclass
class PendingShip:
    card_id: str
    project: str
    created_at: float


def load_bot_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    if not path.is_file():
        raise RuntimeError(
            f"Missing {path}. Create it locally (gitignored) with bot_token, allowed_user_id, and channels."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("bot_token", "allowed_user_id", "channels"):
        if not data.get(key):
            raise RuntimeError(f"Missing required key '{key}' in {path}")
    return data


def is_authorized(cfg: dict[str, Any], user_id: int, channel_id: int) -> str | None:
    """Return the project key for this channel if both user and channel are allowlisted, else None."""
    if int(user_id) != int(cfg["allowed_user_id"]):
        return None
    for proj, cid in (cfg.get("channels") or {}).items():
        if int(cid) == int(channel_id):
            return str(proj)
    return None


def parse_command(text: str) -> tuple[str, list[str]] | None:
    """Parse a `!cmd args...` message; returns None if not a command."""
    stripped = (text or "").strip()
    if not stripped.startswith("!"):
        return None
    parts = stripped[1:].split(None, 1)
    if not parts:
        return None
    cmd = parts[0].lower()
    rest = parts[1].strip() if len(parts) > 1 else ""
    if cmd == "fix":
        # Preserve feedback string intact after card_id.
        sub = rest.split(None, 1)
        return (cmd, sub) if sub else (cmd, [])
    try:
        args = shlex.split(rest) if rest else []
    except ValueError:
        args = rest.split()
    return cmd, args


def build_run_card_argv(cmd: str, args: list[str], project: str) -> list[str] | None:
    """Map a Discord command into a safe `run_card.py` argv (or None if invalid)."""
    base = [sys.executable, str(RUN_CARD_PY)]
    if cmd == "status":
        return [*base, "status"]
    if cmd == "release":
        target = args[0] if args and args[0] in ("staging", "prod") else "staging"
        return [*base, "release-check", "--target", target]
    if cmd == "pr" and args and args[0].isdigit():
        return [*base, "pr", args[0], "--project", project]
    if cmd == "fix" and len(args) >= 2 and args[0].isdigit():
        return [*base, "fix", args[0], args[1], "--project", project]
    if cmd == "e2e" and args and args[0].isdigit():
        argv = [*base, "e2e", args[0], "--project", project, "--max-heal", "2"]
        if "skip" in args[1:] or "--skip-build" in args[1:]:
            argv.append("--skip-build")
        return argv
    if cmd == "ship-dry" and args and args[0].isdigit():
        return [*base, "ship", args[0], "--project", project, "--dry-run"]
    if cmd == "ship-exec" and args and args[0].isdigit():
        return [*base, "ship", args[0], "--project", project, "--yes"]
    return None


def verify_pending_ship(
    pending: dict[int, PendingShip],
    channel_id: int,
    card_id: str,
    now: float | None = None,
) -> PendingShip | None:
    """Consume and return a valid non-expired PendingShip for (channel_id, card_id), else None."""
    now_ts = now if now is not None else time.time()
    item = pending.get(channel_id)
    if not item or item.card_id != card_id:
        return None
    if (now_ts - item.created_at) > SHIP_CONFIRM_TTL_SEC:
        pending.pop(channel_id, None)
        return None
    return pending.pop(channel_id)


def _format_discord_chunk(text: str, limit: int = 1850) -> str:
    clean = (text or "(no output)").strip()
    if len(clean) <= limit:
        return f"```\n{clean}\n```"
    return f"```\n... (truncated)\n{clean[-limit:]}\n```"


async def _run_argv(argv: list[str]) -> tuple[int, str]:
    def _exec() -> tuple[int, str]:
        proc = subprocess.run(
            argv,
            cwd=str(REPO_ROOT),
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        out = "\n".join(p for p in (proc.stdout.strip(), proc.stderr.strip()) if p)
        return proc.returncode, out

    return await asyncio.to_thread(_exec)


def run_bot(config_path: Path = DEFAULT_CONFIG) -> None:
    import discord  # type: ignore[import-not-found]

    cfg = load_bot_config(config_path)
    intents = discord.Intents.default()
    intents.message_content = True
    client = discord.Client(intents=intents)
    pending_ships: dict[int, PendingShip] = {}

    help_text = (
        "**run-card Discord Bridge**\n"
        "- `!status` — active worktrees, PRs, and CI checks\n"
        "- `!release [staging|prod]` — Reck'N release preflight\n"
        "- `!pr <id>` — push branch(es) and open Draft PR(s)\n"
        "- `!fix <id> <feedback>` — headless fix + auto-push to Draft PR\n"
        "- `!e2e <id> [skip]` — Mac Simulator E2E with `--max-heal 2` (`skip` skips rebuild)\n"
        "- `!ship <id>` → shows dry-run plan; reply `!confirm <id>` within 5 min to merge + Odoo + clean"
    )

    @client.event
    async def on_ready() -> None:
        print(f"[discord-bridge] logged in as {client.user} | channels={cfg['channels']}")

    @client.event
    async def on_message(message: Any) -> None:
        if message.author.bot:
            return
        project = is_authorized(cfg, message.author.id, message.channel.id)
        if not project:
            return

        parsed = parse_command(message.content)
        if not parsed:
            return
        cmd, args = parsed

        if cmd == "help":
            await message.reply(help_text)
            return

        if cmd == "ship":
            if not args or not args[0].isdigit():
                await message.reply("Usage: `!ship <card_id>`")
                return
            card_id = args[0]
            argv = build_run_card_argv("ship-dry", [card_id], project)
            assert argv is not None
            await message.reply(f"Checking PRs & plan for `{card_id}` (`{project}`)...")
            rc, out = await _run_argv(argv)
            if rc == 0:
                pending_ships[message.channel.id] = PendingShip(card_id=card_id, project=project, created_at=time.time())
                await message.reply(f"{_format_discord_chunk(out)}\nReply `!confirm {card_id}` within 5 min to merge, update Odoo, and clean.")
            else:
                await message.reply(f"Ship precheck blocked (exit {rc}):\n{_format_discord_chunk(out)}")
            return

        if cmd == "confirm":
            if not args or not args[0].isdigit():
                await message.reply("Usage: `!confirm <card_id>`")
                return
            card_id = args[0]
            item = verify_pending_ship(pending_ships, message.channel.id, card_id)
            if not item:
                await message.reply(f"No active pending `!ship {card_id}` in this channel (expired or not started). Run `!ship {card_id}` first.")
                return
            argv = build_run_card_argv("ship-exec", [card_id], item.project)
            assert argv is not None
            await message.reply(f"Shipping `{card_id}` (`{item.project}`)...")
            rc, out = await _run_argv(argv)
            await message.reply(f"Ship `{card_id}` exit={rc}:\n{_format_discord_chunk(out)}")
            return

        argv = build_run_card_argv(cmd, args, project)
        if not argv:
            await message.reply(f"Unknown or invalid command `!{cmd}`. Type `!help`.")
            return

        await message.reply(f"Running `{cmd}` ({project})...")
        rc, out = await _run_argv(argv)
        await message.reply(f"`!{cmd}` finished (exit={rc}):\n{_format_discord_chunk(out)}")

    client.run(cfg["bot_token"])


if __name__ == "__main__":
    run_bot()
