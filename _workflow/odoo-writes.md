# Odoo writes used by these skills (approved writes only)

All writes go through llm-wiki `tools/odoo-api/odoo.py`. Read `tools/odoo-api/GOTCHAS.md`
before adding a new kind of write. Every write below runs only after the user approved the exact
list in the current turn, and is followed by a read-back.

## Setup

```python
import os, sys
WIKI = os.environ.get("LLM_WIKI", "C:/Users/crono/GIT/appxcale/llm-wiki")
sys.path.insert(0, f"{WIKI}/tools/odoo-api")
from odoo import Odoo, sprint_tag
o = Odoo()                      # raises on missing credentials: STOP and say so
pid = 2                         # from _workflow/projects.yaml; confirm o.project_name(pid)
```

Run it from a scratch script, not a REPL one-liner, so the read-back is in the same run.

## Move a card (sprint tag fires automatically)

```python
o.move_stage(task_id, pid, "Current Sprint")   # stage resolved BY NAME (GOTCHAS #5)
row = o.call("project.task", "read", [[task_id]], {"fields": ["stage_id", "tag_ids", "user_ids"]})[0]
tags = o.call("project.tags", "read", [row["tag_ids"]], {"fields": ["name"]})
```

`move_stage` adds this week's sprint tag on entering *Current Sprint* and next week's on *To do*
(`[4, id]`, other tags survive). Report the stage name and the sprint tag that landed.
Stage names differ in case per board ("In review" vs "In Review"); `stage_id()` matches
case-insensitively and raises with the board's real stage list when a name does not exist.
Do not invent a stage.

## Self-assign

```python
before = o.call("project.task", "read", [[task_id]], {"fields": ["user_ids"]})[0]["user_ids"]
if not before:
    res = o.schedule_task(task_id, owner=o.uid)   # handles GOTCHAS #6/#11/#16
    after = res["after"]
else:
    ...  # STOP: card already has assignees. schedule_task(owner=) REPLACES them. Ask first.
```

Read back `user_ids` and `planned_date_start`. Assigning can stamp a start date (GOTCHAS #11);
mention what landed, do not clear it unless the user asks.

## Chatter note

```python
mid = o.post_note(task_id, "<p>English note text.</p>")   # mt_note subtype, no emails
body = o.note_body(mid)                                    # verify with html.unescape on both sides
```

**NEVER call `o.ask_followers()` or post `mt_comment` (`Discussions`) automatically** — that emails every follower on the card, including the client, without notifying the sender. Any client-facing Odoo message requires a **separate, explicit manual approval** from Camilo showing the exact recipient list and final text.

Never write `description`. Never delete. There is no unlink in odoo.py, by design.

## Timesheets

Use the `log-time` skill. The standup line goes on appXcale card #1516 via llm-wiki
`tools/odoo-api/daily.py [minutes]`, which logs 15 min by default at 09:00 local and prints
its own read-back.

## Links

`o.task_url(pid, task_id)`; never hand-write an Odoo URL.
