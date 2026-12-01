"""Discord client setup, command dispatch, watcher loop, and CLI entrypoint."""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from typing import Any

from bridge.adapters.config import load_bot_config
from bridge.adapters.herdr import list_herdr_agents, read_herdr_pane
from bridge.adapters.runner import run_argv
from bridge.constants import DEFAULT_CONFIG, WATCH_POLL_INTERVAL_SEC, WATCH_READ_LINES
from bridge.core.commands import PendingShip, build_run_card_argv, is_authorized, parse_command
from bridge.core.formatting import format_discord_chunk, format_help_text, format_watch_alert
from bridge.core.watcher import WatchEntry, detect_watch_transitions
from bridge.handlers import handle_herdr_command, handle_ship_command


def run_bot(config_path: Path = DEFAULT_CONFIG) -> None:
    """Start the single-bot Discord client and background pane watcher."""
    import discord  # type: ignore[import-not-found]

    cfg = load_bot_config(config_path)
    intents = discord.Intents.default()
    intents.message_content = True
    client = discord.Client(intents=intents)
    pending_ships: dict[int, PendingShip] = {}
    watched_panes: dict[str, WatchEntry] = {}

    async def _watch_loop() -> None:
        await client.wait_until_ready()
        while not client.is_closed():
            if watched_panes:
                agents = await asyncio.to_thread(list_herdr_agents)
                updated, transitions = detect_watch_transitions(watched_panes, agents)
                watched_panes.clear()
                watched_panes.update(updated)
                for transition in transitions:
                    screen = await asyncio.to_thread(read_herdr_pane, transition.pane_id, WATCH_READ_LINES)
                    ch = client.get_channel(transition.channel_id)
                    if ch is not None:
                        await ch.send(
                            format_watch_alert(transition.pane_id, transition.title, transition.new_status, screen)
                        )
            await asyncio.sleep(WATCH_POLL_INTERVAL_SEC)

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
            await message.reply(format_help_text())
            return
        if await handle_herdr_command(message, cmd, args, watched_panes):
            return
        if await handle_ship_command(message, cmd, args, project, pending_ships):
            return
        argv = build_run_card_argv(cmd, args, project)
        if not argv:
            await message.reply(f"Unknown or invalid command `!{cmd}`. Type `!help`.")
            return
        await message.reply(f"Running `{cmd}` ({project})...")
        rc, out = await run_argv(argv)
        await message.reply(f"`!{cmd}` finished (exit={rc}):\n{format_discord_chunk(out)}")

    client.run(cfg["bot_token"])


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for the Discord bridge."""
    parser = argparse.ArgumentParser(description="Single-bot Discord bridge for run-card and herdr TUIs.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="Path to discord.local.json")
    args = parser.parse_args(argv)
    run_bot(config_path=args.config)
    return 0
