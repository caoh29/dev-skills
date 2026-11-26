#!/usr/bin/env python3
"""PreToolUse guard that keeps production read-only while a debug skill is active.

Registered by the skill's frontmatter `hooks`, it runs before every Bash call.
It reads the hook JSON on stdin and prints exactly one JSON line (a decision)
or nothing (no opinion). It always exits 0. Standard library only.

- Commands that never reach production get no decision.
- A production command that writes (SQL, files, services, git, Redis, the broker,
  Celery control, HTTP writes, AWS writes, uploads) is denied, or, while fix mode is active
  (FIX_MODE_FILE holds an ISO expiry in the future), turned into an "ask".
- Input it cannot parse is denied: the guard fails closed.

The implementation is shared by every debug skill; only the block below differs.
Tests: uv run --no-project --with pytest python -m pytest -q
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from datetime import datetime, timezone
from pathlib import Path

# --- per-skill configuration ---------------------------------------------------
SKILL_NAME = "debug-reckn"
# Hostnames, SSH aliases and key names that mean "this command talks to production or staging".
PROD_MARKERS = (
    "reckn-prod",
    "reckn-dev",
    "Reckn-Prod.pem",
    "Reckn-Dev.pem",
    "app.reckn.us",
    "admin.reckn.us",
    "reckn-test.reckn.us",
    "testing.reckn.us",
    "reckn-lb-",
)
# Identities this skill must never use: the app's own AWS keys from reckn-backend/.env.
FORBIDDEN_IDENTITIES = ("AWS_SECRET_ACCESS_KEY", "AWS_ACCESS_KEY_ID")
# Fix mode is active while this file holds an ISO expiry in the future (see fix-mode.md).
FIX_MODE_FILE: Path | None = Path("C:/Users/crono/GIT/dev-skills/state/reckn/.fix-mode")
# -------------------------------------------------------------------------------

FIX_REASON = "FIX MODE: write to production — confirm, backup taken, logged in ops-log"
WATCHED_TOOLS = {"Bash", "PowerShell"}

_I = re.IGNORECASE
REACH = re.compile(
    r"(?:^|[\s;&|(`'\"])(?:ssh|scp|rsync|psql|pg_dump|pg_dumpall|pg_restore|pm2|aws)(?=\s|$)"
)
DB_CLIENT = re.compile(r"\b(?:psql|pg_dump|pg_restore|sqlite3|mysql|dbshell)\b", _I)
HTTP_CLIENT = re.compile(r"\b(?:curl|wget)\b", _I)
REDIS_CLIENT = re.compile(r"\bredis-cli\b")

# (category, pattern, scope). scope: "any" = whole command, "db" = only with a DB client
# (case-insensitive), "redis" = only with redis-cli (case-insensitive),
# "http" / "http_i" = only with curl/wget (case-sensitive / insensitive).
RULES = [
    ("SQL write", r"\b(?:INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|MERGE|UPSERT|VACUUM|REINDEX|CLUSTER|REFRESH|LOCK|CALL|COMMENT\s+ON|SECURITY\s+LABEL)\b", "db"),
    ("SQL write", r"\bCOPY\b[^;]*\bFROM\b", "db"),
    ("SQL write", r"\bTO\s+PROGRAM\b|\bCOPY\b[^;]*\bTO\s+'", "db"),
    ("SQL write", r"\bDO\s+\$", "db"),
    ("SQL read-write transaction", r"\bREAD\s+WRITE\b", "db"),
    ("SQL read-only disabled", r"transaction_read_only\s*(?:=|\bTO\b)\s*'?(?:off|false|0|no)\b", "db"),
    ("SQL admin function", r"\b(?:pg_terminate_backend|pg_cancel_backend|pg_reload_conf|pg_rotate_logfile|lo_import|lo_export|lo_unlink|dblink\w*|setval|set_config)\s*\(", "db"),
    ("SQL script file", r"\bpsql\b[^|;&]*\s(?:-f|--file)(?:\s|=)|\\i\s|\\o\s", "db"),
    ("database dump/restore", r"\bpg_(?:dump|dumpall|restore)\b", "any"),
    ("Redis write", r"\b(?:SET|SETEX|SETNX|PSETEX|MSET|MSETNX|GETSET|GETDEL|DEL|UNLINK|FLUSHALL|FLUSHDB|EXPIRE|PEXPIRE|EXPIREAT|PERSIST|RENAME|RENAMENX|MOVE|COPY|SWAPDB|LPUSH|RPUSH|LPOP|RPOP|BLPOP|BRPOP|LMOVE|LREM|LSET|LTRIM|SADD|SREM|SPOP|SMOVE|ZADD|ZREM|ZINCRBY|HSET|HSETNX|HMSET|HDEL|HINCRBY|INCR|INCRBY|DECR|DECRBY|APPEND|SETRANGE|XADD|XDEL|XTRIM|PUBLISH|EVAL|EVALSHA|SCRIPT|FUNCTION|FCALL|SHUTDOWN|REPLICAOF|SLAVEOF|MIGRATE|RESTORE|SAVE|BGSAVE|BGREWRITEAOF|CONFIG\s+(?:SET|REWRITE|RESETSTAT)|CLIENT\s+KILL|ACL\s+(?:SETUSER|DELUSER))\b", "redis"),
    ("message broker write", r"\brabbitmqctl\s+(?!list_|status\b|cluster_status\b|environment\b|report\b|ping\b|node_health_check\b)\S+|\brabbitmqadmin\b[^|;&]*\b(?:delete|purge|publish|declare|close|import)\b", "any"),
    ("Celery control", r"\bcelery\b[^|;&]*\s(?:purge|call|control|upgrade|migrate|multi|amqp|shell)\b", "any"),
    ("pm2 process control", r"\bpm2\s+(?:restart|reload|stop|delete|del|start|kill|flush|save|resurrect|scale|reset|update|startup|unstartup|install|uninstall|link|deploy|sendSignal|trigger|set)\b", "any"),
    ("service control", r"\bsystemctl\s+(?:--?\S+\s+)*(?:restart|stop|start|reload|try-restart|reload-or-restart|enable|disable|mask|unmask|kill|daemon-reload|edit|set-property|isolate|reboot|poweroff)\b", "any"),
    ("service control", r"\bservice\s+\S+\s+(?:restart|stop|start|reload)\b|\bnginx\s+-s\b", "any"),
    ("filesystem write", r"(?<![\w.-])(?:rm|mv|cp|chmod|chown|chgrp|tee|ln|touch|mkdir|rmdir|truncate|dd|shred|unlink|install|mount|umount)\s", "any"),
    ("in-place edit", r"\bsed\b[^|;&]*\s-(?:[a-zA-Z]*i[a-zA-Z]*|-in-place)\b|\bperl\s+-\w*i", "any"),
    ("process control", r"(?<![\w.-])(?:kill|pkill|killall|reboot|shutdown|halt|poweroff)\b", "any"),
    ("account or system change", r"(?<![\w.-])(?:useradd|userdel|usermod|groupadd|passwd|chpasswd|visudo|crontab\s+-[eri]|ufw|iptables|certbot)\b", "any"),
    ("package install", r"\b(?:apt|apt-get|yum|dnf|snap)\s+(?:install|remove|purge|upgrade|update|autoremove)\b|\bpip3?\s+install\b|\bnpm\s+(?:install|i|ci|run|publish|uninstall)\b|\bdpkg\s+-i\b", "any"),
    ("git write", r"\bgit\s+(?:-C\s+\S+\s+)?(?:push|pull|reset|checkout|commit|merge|rebase|stash|clean|fetch|switch|restore|cherry-pick|revert|tag|am|apply|rm|mv|add|init|clone|gc|prune|update-ref)\b", "any"),
    ("privilege escalation", r"\b(?:sudo|doas|pkexec)\b|(?<![\w./-])su\s+-", "any"),
    ("remote script execution", r"\b(?:bash|sh|zsh|dash)\s+-s\b|\bpython[\d.]*\s+-c\b|\b(?:perl|ruby|node)\s+-e\b|\beval\s", "any"),
    ("HTTP write", r"(?:^|\s)-X\s*(?:POST|PUT|PATCH|DELETE)\b|--request[\s=]+(?:POST|PUT|PATCH|DELETE)\b", "http"),
    ("HTTP write", r"(?:^|\s)(?:-d|-F|-T|--data(?:-\w+)?|--form(?:-string)?|--upload-file|--json|--post-data|--post-file|--body-data|--method=(?:POST|PUT|PATCH|DELETE))(?=[\s=]|$)", "http"),
]
COMPILED = [(name, re.compile(rx, _I if scope in ("db", "redis", "http_i") else 0), scope) for name, rx, scope in RULES]

QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
REDIRECT = re.compile(r"(?<![=<>-])\d?>{1,2}(?![=&])\s*(\S+)")
PATHLIKE = re.compile(r"""^["']?(?:[/~.$]|[\w-]+\.[A-Za-z]\w*|[\w-]+/)""")
MANAGE = re.compile(r"\b(?:manage\.py|django-admin)\s+([\w-]+)")
MANAGE_READS = {"showmigrations", "check", "help", "version"}
REMOTE_PATH = re.compile(r"^(?:[\w.-]+@)?[\w.-]{2,}:")
SEPARATORS = re.compile(r"[;&|]")
AWS_GLOBALS_WITH_VALUE = {
    "--profile", "--region", "--output", "--endpoint-url", "--query", "--color",
    "--ca-bundle", "--cli-read-timeout", "--cli-connect-timeout",
}
AWS_WRITE_OP = re.compile(
    r"^(?:put|create|delete|update|modify|terminate|run|start|stop|reboot|attach|detach|"
    r"associate|disassociate|send|invoke|publish|restore|copy|register|deregister|authorize|"
    r"revoke|import|enable|disable|reset|set|add|remove|apply|execute|cancel|rotate|upload|"
    r"tag|untag|change|replace|accept|reject|purchase|request|release|allocate|lock|unlock|"
    r"batch-(?:write|delete|put|update|execute)|admin-(?!get|list|describe))"
)
AWS_S3_WRITES = {"cp", "mv", "rm", "sync", "mb", "rb", "presign", "website"}


def _out(decision: str, reason: str) -> dict:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def _deny(reason: str) -> dict:
    return _out("deny", f"{SKILL_NAME} guard: {reason}")


def _tokens(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def _aws_write(command: str) -> str | None:
    for m in re.finditer(r"\baws\s+([^;&|]*)", command):
        toks = _tokens(m.group(1))
        words, skip = [], False
        for t in toks:
            if skip:
                skip = False
                continue
            if t.startswith("-"):
                skip = t in AWS_GLOBALS_WITH_VALUE and not words
                continue
            words.append(t)
            if len(words) == 2:
                break
        if len(words) < 2:
            continue
        service, op = words
        if (service == "s3" and op in AWS_S3_WRITES) or AWS_WRITE_OP.match(op):
            return f"aws {service} {op}"
    return None


def _copy_upload(command: str) -> str | None:
    for m in re.finditer(r"(?:^|[\s;&|(])(scp|rsync)\s+([^;&|]*)", command):
        args = [t for t in _tokens(m.group(2)) if not t.startswith("-")]
        if args and REMOTE_PATH.match(args[-1]) and not re.match(r"^[A-Za-z]:[\\/]", args[-1]):
            return f"{m.group(1)} upload to {args[-1]}"
    return None


def _remote_redirect(command: str) -> str | None:
    for q in QUOTED.findall(command):
        for m in REDIRECT.finditer(q[1:-1]):
            target = m.group(1)
            if target.startswith(("/dev/null", "&")):
                continue
            if PATHLIKE.match(target):
                return f"> {target}"
    return None


def find_write(command: str) -> tuple[str, str] | None:
    """Return (category, matched text) for the first write found, or None."""
    has_db = bool(DB_CLIENT.search(command))
    has_http = bool(HTTP_CLIENT.search(command))
    has_redis = bool(REDIS_CLIENT.search(command))
    for name, rx, scope in COMPILED:
        if ((scope == "db" and not has_db) or (scope == "redis" and not has_redis)
                or (scope.startswith("http") and not has_http)):
            continue
        m = rx.search(command)
        if m:
            return name, m.group(0).strip()
    for m in MANAGE.finditer(command):
        if m.group(1) not in MANAGE_READS:
            return "Django management command", m.group(0)
    for name, check in (
        ("AWS write", _aws_write),
        ("file upload", _copy_upload),
        ("remote redirect", _remote_redirect),
    ):
        hit = check(command)
        if hit:
            return name, hit
    return None


def reaches_production(text: str, markers) -> bool:
    lowered = text.lower()
    return bool(REACH.search(text)) or any(m.lower() in lowered for m in markers)


def fix_mode_state(fix_mode_file: Path | None, now: datetime) -> str:
    """'active', 'expired', 'malformed' or 'off'."""
    if fix_mode_file is None:
        return "off"
    try:
        first = fix_mode_file.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    except (OSError, IndexError):
        return "off"
    try:
        expires = datetime.fromisoformat(first.replace("Z", "+00:00"))
    except ValueError:
        return "malformed"
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    return "active" if expires > now else "expired"


def decide(raw: str, *, markers=PROD_MARKERS, fix_mode_file=FIX_MODE_FILE,
           now: datetime | None = None, forbidden=()) -> dict | None:
    now = now or datetime.now(timezone.utc)
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return _deny("could not parse the hook input; failing closed.")
    if not isinstance(data, dict):
        return _deny("hook input is not a JSON object; failing closed.")
    if data.get("tool_name") not in WATCHED_TOOLS:
        return None
    tool_input = data.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        if reaches_production(raw, markers):
            return _deny("hook input has no command string but mentions production; failing closed.")
        return None
    if not reaches_production(command, markers):
        return None
    for ident in forbidden:
        if ident.lower() in command.lower():
            return _deny(f"`{ident}` is a write-capable identity this skill never uses. Use the debug identity, or stop and ask.")
    hit = find_write(command)
    if hit is None:
        return None
    category, snippet = hit
    state = fix_mode_state(fix_mode_file, now)
    if state == "active":
        return _out("ask", f"{FIX_REASON} ({category}: `{snippet}`)")
    note = {
        "expired": " Fix mode has expired.",
        "malformed": " The fix-mode file is malformed.",
    }.get(state, "")
    return _deny(
        f"production is read-only (investigate mode).{note} Blocked {category}: `{snippet}`. "
        "Stop and ask the human; see SKILL.md Hard Rules."
    )


def main() -> None:
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
        result = decide(raw, markers=PROD_MARKERS, fix_mode_file=FIX_MODE_FILE,
                        forbidden=FORBIDDEN_IDENTITIES)
    except Exception as exc:  # fail closed on any bug in the guard itself
        result = _deny(f"internal error ({type(exc).__name__}); failing closed.")
    if result is not None:
        sys.stdout.write(json.dumps(result) + "\n")
        sys.stdout.flush()
    sys.exit(0)


if __name__ == "__main__":
    main()
