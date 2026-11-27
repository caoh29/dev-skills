# Gathering context for a card (read-only)

## Odoo

```python
import os, sys
WIKI = os.environ.get("LLM_WIKI", "C:/Users/crono/GIT/appxcale/llm-wiki")
sys.path.insert(0, f"{WIKI}/tools/odoo-api")
from odoo import Odoo
o = Odoo()
card = o.read_tasks([task_id])[0]          # name, description, stage, user_ids, deadline
chatter = o.task_chatter([task_id]).get(task_id, [])
pid = o.call("project.task", "read", [[task_id]], {"fields": ["project_id"]})[0]["project_id"][0]
url = o.task_url(pid, task_id)
```

`read_tasks` does not return `project_id`, hence the extra read. Map `pid` to a key in
`projects.yaml` by `odoo_project_id`. A card on an unknown board: stop and ask.

Use the description for the problem statement and the chatter for decisions and findings
(newest wins). Quote at most one short line; summarise the rest.

### Odoo attachments

Download any task attachments (images, videos, PDFs) into `<batch_dir>/assets/<id>/` instead of
leaving planners to look them up manually:

```bash
python C:/Users/crono/GIT/dev-skills/_workflow/fetch_attachments.py <id1> <id2> --out <batch_dir>/assets
```

## Wiki

Under `<WIKI>/<wiki_client_dir>/`: `overview.md`, `index.md`, `repos.md`, `odoo-tasks.md`, and
meetings whose title matches the card topic. The `llm-wiki` skill holds the reading order.
Wiki facts are claims: re-check against the repo before putting them in Evidence.

## Personal facts

`DEV_SKILLS/state/<p>/facts.md`, then Engram `mem_search` on `<p>/facts` if available.

## Repos

For each repo the card touches:

```bash
git -C <path> fetch --quiet origin <integration>          # read-only network call
git -C <path> log --oneline -10 origin/<integration>
git -C <path> show origin/<integration>:<guidance file>   # CLAUDE.md, AGENTS.md, openspec/config.yaml
git -C <path> grep -n "<symbol>" origin/<integration> -- <dir>
```

Read from `origin/<integration>`, not the working tree: the checkout may be on another branch.
Record the short SHA per repo in the context block ("re-checked on origin/dev on DATE at SHA").

## Classify

Apply `sizing.md`. Write the plan table, then STOP for OK.
