# Knowledge routing: where a fact goes

Every skill in this repo routes what it learns by audience. Decide with the table, then follow
the write rule for that destination.

| The fact is about | Example | Destination | Write rule |
|---|---|---|---|
| A client or team project, true for everyone | deploy flow, branch policy, client decision, environment URL | llm-wiki (`wiki/clients/<client>/…`, `wiki/company/…`) | PROPOSE the edit (file, section, exact text, evidence). Never write. The user applies it or approves a separate wiki session. |
| How an agent should work inside one repo | test command, layer rule, "API_v1 is frozen" | that repo's `CLAUDE.md` / `AGENTS.md` | PROPOSE the edit. Never write to a client repo from these skills. |
| Camilo's own plan, day or episodic context | allocation %, today's cards, a gotcha he hit | `state/<project>/…` then Engram | Write the state file, then mirror per `sync_state.md`. |
| Routing facts for these skills | Odoo project id, integration branch, repo path | `_workflow/projects.yaml` | Propose the diff, apply on OK. |
| Live status (what stage, who owns, hours) | card in In Progress | Odoo itself | Never cache as a fact. Read it live. |

Engram topic keys: `<project>/sprint`, `<project>/daily`, `<project>/facts`.
If Engram is unavailable, keep `engram_sync: pending` in the file; the next run syncs it.
Do not use Claude's local auto-memory for any of this.

## Staleness rule

A fact read from the wiki, a repo guidance file, `projects.yaml`, a state file or Engram is a
claim. Live evidence wins:

1. Live sources are Odoo (via llm-wiki `tools/odoo-api/odoo.py`), git (`git -C <repo> …`,
   `git remote show origin`), `gh`, and the file system (does the workflow file exist?).
2. When a read fact contradicts live evidence, flag it in the output as
   `STALE: <fact> (source) vs <live evidence> (command)`.
3. Propose the fix at the fact's destination from the table above. Do not silently use either
   version for anything irreversible: stop and ask which is right when the action depends on it.
4. Record the confirmed correction in `state/<p>/facts.md` (and Engram) so the next run does not
   rediscover it.

## Approval rule (all destinations except state files)

Odoo writes, wiki edits, repo guidance edits and production actions: propose, STOP for an
explicit OK, act, then read back from the live system and report what actually landed.
Never delete. Never overwrite an Odoo description (llm-wiki `tools/odoo-api/GOTCHAS.md` #2):
post a chatter note instead.
