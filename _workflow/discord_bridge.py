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
    if cmd in ("fix", "say"):
        # Preserve trailing message intact after first target/id token.
        sub = rest.split(None, 1)
        return (cmd, sub) if sub else (cmd, [])
    try:
        args = shlex.split(rest) if rest else []
    except ValueError:
        args = rest.split()
    return cmd, args


def list_herdr_agents() -> list[dict[str, Any]]:
    """Query `herdr agent list` and return the agent list (empty if herdr unavailable)."""
    proc = subprocess.run(
        ["herdr", "agent", "list"],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    try:
        data = json.loads(proc.stdout)
        return list((data.get("result") or {}).get("agents") or [])
    except json.JSONDecodeError:
        return []


def resolve_herdr_target(agents: list[dict[str, Any]], query: str) -> dict[str, Any] | None:
    """Match a pane_id (e.g. wP:pD), terminal_id, or substring of title/cwd (e.g. 3744)."""
    q = (query or "").strip().lower()
    if not q:
        return None
    for a in agents:
        if q in (str(a.get("pane_id") or "").lower(), str(a.get("terminal_id") or "").lower()):
            return a
    # Prefer working panes when matching by substring (e.g. card id "3744").
    matches = [
        a for a in agents
        if q in str(a.get("terminal_title_stripped") or "").lower()
        or q in str(a.get("cwd") or "").lower()
    ]
    if not matches:
        return None
    working = [a for a in matches if a.get("agent_status") == "working"]
    return working[0] if working else matches[0]


def format_agents_list(agents: list[dict[str, Any]]) -> str:
    if not agents:
        return "No active herdr agents found."
    lines = []
    for a in agents:
        status = a.get("agent_status") or "?"
        icon = "🟢" if status == "working" else "⚪"
        pane = a.get("pane_id") or "?"
        kind = a.get("agent") or "?"
        title = (a.get("terminal_title_stripped") or "").strip()[:55]
        lines.append(f"{icon} `{pane}` [{kind}/{status}] {title}")
    return "\n".join(lines)


def _strip_ansi(text: str) -> str:
    import re
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text or "")


def read_herdr_pane(pane_id: str, lines: int = 40) -> str:
    proc = subprocess.run(
        ["herdr", "agent", "read", pane_id, "--lines", str(lines)],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    raw = proc.stdout.strip() or proc.stderr.strip()
    try:
        parsed = json.loads(raw)
        res = parsed.get("result") or {}
        text = res.get("text") or res.get("output") or res.get("content") or raw
        return _strip_ansi(str(text))
    except json.JSONDecodeError:
        return _strip_ansi(raw)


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
    # watched_panes: pane_id -> (channel_id, last_status, label)
    watched_panes: dict[str, tuple[int, str, str]] = {}

    help_text = (
        "**run-card Discord Bridge**\n"
        "- `!agents` — list all live herdr TUI panes (`pane_id`, status, title)\n"
        "- `!read <id|pane> [lines]` — read live TUI screen (e.g. `!read 3744`)\n"
        "- `!say <id|pane> <msg>` — send a chat reply or `/exit` to a live TUI (e.g. `!say 3744 /exit`)\n"
        "- `!keys <id|pane> <key...>` — send raw keys (e.g. `!keys 3744 enter`)\n"
        "- `!watch <id|pane>` / `!unwatch <id|pane>` — auto-ping with TUI output when agent finishes (`working` → `idle`)\n"
        "- `!status` — active worktrees, PRs, and CI checks\n"
        "- `!release [staging|prod]` — Reck'N release preflight\n"
        "- `!pr <id>` — push branch(es) and open Draft PR(s)\n"
        "- `!fix <id> <feedback>` — headless fix + auto-push to Draft PR\n"
        "- `!e2e <id> [skip]` — Mac Simulator E2E with `--max-heal 2`\n"
        "- `!ship <id>` → shows dry-run plan; reply `!confirm <id>` within 5 min"
    )

    async def _watch_loop() -> None:
        await client.wait_until_ready()
        while not client.is_closed():
            if watched_panes:
                agents = await asyncio.to_thread(list_herdr_agents)
                by_pane = {str(a.get("pane_id")): a for a in agents}
                for pane_id, (chan_id, prev_status, label) in list(watched_panes.items()):
                    agent = by_pane.get(pane_id)
                    if not agent:
                        continue
                    cur_status = str(agent.get("agent_status") or "unknown")
                    title = str(agent.get("terminal_title_stripped") or label)
                    if prev_status == "working" and cur_status != "working":
                        screen = await asyncio.to_thread(read_herdr_pane, pane_id, 35)
                        ch = client.get_channel(chan_id)
                        if ch is not None:
                            await ch.send(
                                f"🔔 **TUI `{pane_id}` ({title}) ahora está `{cur_status}`** "
                                f"(respondé con `!say {pane_id} <msg>` o `!say {pane_id} /exit`):\n"
                                f"{_format_discord_chunk(screen)}"
                            )
                    watched_panes[pane_id] = (chan_id, cur_status, title)
            await asyncio.sleep(10)

    @client.event
    async def on_ready() -> None:
        print(f"[discord-bridge] logged in as {client.user} | channels={cfg['channels']}")
        if not getattr(client, "_watch_started", False):
            client._watch_started = True
            client.loop.create_task(_watch_loop())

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

        if cmd == "agents":
            agents = await asyncio.to_thread(list_herdr_agents)
            await message.reply(format_agents_list(agents)[:1950])
            return

        if cmd == "read":
            if not args:
                await message.reply("Usage: `!read <card_id|pane_id> [lines]` (e.g. `!read 3744`)")
                return
            agents = await asyncio.to_thread(list_herdr_agents)
            hit = resolve_herdr_target(agents, args[0])
            if not hit:
                await message.reply(f"No herdr pane matched `{args[0]}`. Try `!agents`.")
                return
            lines = int(args[1]) if len(args) > 1 and args[1].isdigit() else 40
            pane_id = str(hit["pane_id"])
            screen = await asyncio.to_thread(read_herdr_pane, pane_id, lines)
            await message.reply(
                f"**`{pane_id}` [{hit.get('agent')}/{hit.get('agent_status')}]** {hit.get('terminal_title_stripped')}\n"
                f"{_format_discord_chunk(screen)}"
            )
            return

        if cmd == "say":
            if len(args) < 2:
                await message.reply("Usage: `!say <card_id|pane_id> <message>` (e.g. `!say 3744 /exit`)")
                return
            agents = await asyncio.to_thread(list_herdr_agents)
            hit = resolve_herdr_target(agents, args[0])
            if not hit:
                await message.reply(f"No herdr pane matched `{args[0]}`. Try `!agents`.")
                return
            pane_id = str(hit["pane_id"])
            rc, out = await _run_argv(["herdr", "agent", "prompt", pane_id, args[1]])
            await message.reply(f"Sent to `{pane_id}` (exit={rc}): `{args[1]}`" + (f"\n{_format_discord_chunk(out, 400)}" if rc != 0 else ""))
            return

        if cmd == "keys":
            if len(args) < 2:
                await message.reply("Usage: `!keys <card_id|pane_id> <key...>` (e.g. `!keys 3744 enter`)")
                return
            agents = await asyncio.to_thread(list_herdr_agents)
            hit = resolve_herdr_target(agents, args[0])
            if not hit:
                await message.reply(f"No herdr pane matched `{args[0]}`. Try `!agents`.")
                return
            pane_id = str(hit["pane_id"])
            rc, out = await _run_argv(["herdr", "agent", "send-keys", pane_id, *args[1:]])
            await message.reply(f"Keys sent to `{pane_id}` (exit={rc}): `{' '.join(args[1:])}`")
            return

        if cmd == "watch":
            if not args:
                await message.reply("Usage: `!watch <card_id|pane_id>` (e.g. `!watch 3744`)")
                return
            agents = await asyncio.to_thread(list_herdr_agents)
            hit = resolve_herdr_target(agents, args[0])
            if not hit:
                await message.reply(f"No herdr pane matched `{args[0]}`. Try `!agents`.")
                return
            pane_id = str(hit["pane_id"])
            status = str(hit.get("agent_status") or "unknown")
            title = str(hit.get("terminal_title_stripped") or pane_id)
            watched_panes[pane_id] = (message.channel.id, status, title)
            await message.reply(f"👀 Watching `{pane_id}` ({title}, currently `{status}`). I'll ping here with the TUI screen as soon as it finishes.")
            return

        if cmd == "unwatch":
            if not args:
                watched_panes.clear()
                await message.reply("Stopped watching all panes.")
                return
            agents = await asyncio.to_thread(list_herdr_agents)
            hit = resolve_herdr_target(agents, args[0])
            key = str(hit["pane_id"]) if hit else args[0]
            watched_panes.pop(key, None)
            await message.reply(f"Stopped watching `{key}`.")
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
