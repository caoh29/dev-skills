"""Async Discord command handlers for herdr TUI controls and two-step ship confirmation."""
from __future__ import annotations

import asyncio
import time
from typing import Any

from bridge.adapters.herdr import (
    list_herdr_agents,
    prompt_herdr_pane,
    read_herdr_pane,
    send_herdr_keys,
)
from bridge.adapters.runner import run_argv
from bridge.constants import DISCORD_ERROR_CHUNK_LIMIT, DISCORD_LIST_LIMIT
from bridge.core.commands import (
    PendingShip,
    build_run_card_argv,
    parse_read_lines,
    resolve_herdr_target,
    verify_pending_ship,
)
from bridge.core.formatting import format_agents_list, format_discord_chunk
from bridge.core.watcher import WatchEntry


async def _resolve_pane_or_reply(message: Any, query: str) -> dict[str, Any] | None:
    agents = await asyncio.to_thread(list_herdr_agents)
    hit = resolve_herdr_target(agents, query)
    if not hit:
        await message.reply(f"No herdr pane matched `{query}`. Try `!agents`.")
    return hit


async def handle_herdr_command(
    message: Any,
    cmd: str,
    args: list[str],
    watched_panes: dict[str, WatchEntry],
) -> bool:
    """Handle herdr TUI commands (`agents`, `read`, `say`, `keys`, `watch`, `unwatch`)."""
    if cmd == "agents":
        agents = await asyncio.to_thread(list_herdr_agents)
        await message.reply(format_agents_list(agents)[:DISCORD_LIST_LIMIT])
        return True

    if cmd == "read":
        if not args:
            await message.reply("Usage: `!read <card_id|pane_id> [lines]` (e.g. `!read 3744`)")
            return True
        hit = await _resolve_pane_or_reply(message, args[0])
        if not hit:
            return True
        pane_id = str(hit["pane_id"])
        screen = await asyncio.to_thread(read_herdr_pane, pane_id, parse_read_lines(args))
        header = f"**`{pane_id}` [{hit.get('agent')}/{hit.get('agent_status')}]** {hit.get('terminal_title_stripped')}"
        await message.reply(f"{header}\n{format_discord_chunk(screen)}")
        return True

    if cmd == "say":
        if len(args) < 2:
            await message.reply("Usage: `!say <card_id|pane_id> <message>` (e.g. `!say 3744 /exit`)")
            return True
        hit = await _resolve_pane_or_reply(message, args[0])
        if not hit:
            return True
        pane_id = str(hit["pane_id"])
        rc, out = await prompt_herdr_pane(pane_id, args[1])
        suffix = f"\n{format_discord_chunk(out, DISCORD_ERROR_CHUNK_LIMIT)}" if rc != 0 else ""
        await message.reply(f"Sent to `{pane_id}` (exit={rc}): `{args[1]}`{suffix}")
        return True

    if cmd == "keys":
        if len(args) < 2:
            await message.reply("Usage: `!keys <card_id|pane_id> <key...>` (e.g. `!keys 3744 enter`)")
            return True
        hit = await _resolve_pane_or_reply(message, args[0])
        if not hit:
            return True
        pane_id = str(hit["pane_id"])
        rc, _ = await send_herdr_keys(pane_id, args[1:])
        await message.reply(f"Keys sent to `{pane_id}` (exit={rc}): `{' '.join(args[1:])}`")
        return True

    if cmd == "watch":
        if not args:
            await message.reply("Usage: `!watch <card_id|pane_id>` (e.g. `!watch 3744`)")
            return True
        hit = await _resolve_pane_or_reply(message, args[0])
        if not hit:
            return True
        pane_id = str(hit["pane_id"])
        status = str(hit.get("agent_status") or "unknown")
        title = str(hit.get("terminal_title_stripped") or pane_id)
        watched_panes[pane_id] = WatchEntry(channel_id=message.channel.id, last_status=status, label=title)
        await message.reply(
            f"👀 Watching `{pane_id}` ({title}, currently `{status}`). "
            "I'll ping here with the TUI screen as soon as it finishes."
        )
        return True

    if cmd == "unwatch":
        if not args:
            watched_panes.clear()
            await message.reply("Stopped watching all panes.")
            return True
        agents = await asyncio.to_thread(list_herdr_agents)
        hit = resolve_herdr_target(agents, args[0])
        key = str(hit["pane_id"]) if hit else args[0]
        watched_panes.pop(key, None)
        await message.reply(f"Stopped watching `{key}`.")
        return True

    return False


async def handle_ship_command(
    message: Any,
    cmd: str,
    args: list[str],
    project: str,
    pending_ships: dict[int, PendingShip],
) -> bool:
    """Handle two-step `!ship` and `!confirm` commands."""
    if cmd == "ship":
        if not args or not args[0].isdigit():
            await message.reply("Usage: `!ship <card_id>`")
            return True
        card_id = args[0]
        argv = build_run_card_argv("ship-dry", [card_id], project)
        assert argv is not None
        await message.reply(f"Checking PRs & plan for `{card_id}` (`{project}`)...")
        rc, out = await run_argv(argv)
        if rc == 0:
            pending_ships[message.channel.id] = PendingShip(card_id=card_id, project=project, created_at=time.time())
            await message.reply(
                f"{format_discord_chunk(out)}\n"
                f"Reply `!confirm {card_id}` within 5 min to merge, update Odoo, and clean."
            )
        else:
            await message.reply(f"Ship precheck blocked (exit {rc}):\n{format_discord_chunk(out)}")
        return True

    if cmd == "confirm":
        if not args or not args[0].isdigit():
            await message.reply("Usage: `!confirm <card_id>`")
            return True
        card_id = args[0]
        item = verify_pending_ship(pending_ships, message.channel.id, card_id)
        if not item:
            await message.reply(
                f"No active pending `!ship {card_id}` in this channel (expired or not started). "
                f"Run `!ship {card_id}` first."
            )
            return True
        argv = build_run_card_argv("ship-exec", [card_id], item.project)
        assert argv is not None
        await message.reply(f"Shipping `{card_id}` (`{item.project}`)...")
        rc, out = await run_argv(argv)
        await message.reply(f"Ship `{card_id}` exit={rc}:\n{format_discord_chunk(out)}")
        return True

    return False
