"""Tests for guard.py, the PreToolUse hook that keeps production read-only.

The same file ships with every debug skill that carries guard.py. The tests
pass their own markers and fix-mode file, so they do not depend on the
per-skill configuration at the top of guard.py.

Run: uv run --no-project --with pytest python -m pytest -q
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

GUARD_PATH = Path(__file__).resolve().parent.parent / "guard.py"
_spec = importlib.util.spec_from_file_location("debug_guard", GUARD_PATH)
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)

MARKERS = ("prod.example.com", "prod-alias")
NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
FIX_REASON = "FIX MODE: write to production — confirm, backup taken, logged in ops-log"


def payload(command: str, tool: str = "Bash") -> str:
    return json.dumps(
        {
            "tool_name": tool,
            "tool_input": {"command": command},
            "cwd": "/repo",
            "session_id": "test-session",
        }
    )


def run(command: str, fix_mode_file: Path | None = None, tool: str = "Bash"):
    return guard.decide(
        payload(command, tool), markers=MARKERS, fix_mode_file=fix_mode_file, now=NOW
    )


def decision(result):
    assert result is not None, "expected a decision, got none"
    out = result["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse"
    assert out["permissionDecisionReason"]
    return out["permissionDecision"]


# --- reads and local commands produce no decision -----------------------------

ALLOWED = [
    "ssh prod-alias 'tail -n 50 /srv/debug/logs/django/errors.log'",
    "ssh prod-alias 'pm2 logs 0 --lines 50 --nostream'",
    "ssh prod-alias 'pm2 ls'",
    "ssh prod-alias 'pm2 describe 0'",
    "ssh prod-alias 'journalctl -u nginx --since \"2026-11-25\" --no-pager | tail -n 20'",
    "ssh prod-alias 'grep -c \"DELETE /api\" /var/log/nginx/access.log'",
    "ssh prod-alias \"awk '\\$1 >= \\\"2026-11-25\\\"' /srv/debug/logs/django/nomina.log\"",
    "ssh prod-alias 'ls /srv/debug/logs 2>/dev/null; uptime 2>&1'",
    "ssh prod-alias 'psql -X -d nomina_db -c \"BEGIN READ ONLY; SELECT estado, count(*) FROM debug.nominas GROUP BY 1; ROLLBACK;\"'",
    "ssh prod-alias 'psql -X -c \"BEGIN READ ONLY; SELECT count(*) FROM debug.nominas WHERE anio > 2025; ROLLBACK;\"'",
    "ssh prod-alias 'cd /app && venv/bin/python manage.py showmigrations --plan'",
    "ssh prod-alias 'venv/bin/python manage.py check'",
    "ssh prod-alias 'tail -n 500 /srv/debug/logs/pm2/out.log' > \"$SCRATCH/scan.tsv\"",
    "scp prod-alias:/srv/debug/logs/django/errors.log ./scratch/errors.log",
    "aws sts get-caller-identity --profile ro",
    "aws logs filter-log-events --log-group-name /x --start-time 1 --end-time 2",
    "aws ec2 describe-instances --profile ro",
    "curl -s https://prod.example.com/api/health",
    "curl -s -o /dev/null -w '%{http_code}' https://prod.example.com/",
    "git push origin feature-branch",
    "rm -rf build && mkdir build",
    "curl -X POST https://localhost:8000/api/test -d '{}'",
    "ssh-keygen -t ed25519 -f ~/.ssh/debug-key",
    "ssh prod-alias 'redis-cli INFO keyspace; redis-cli LLEN celery'",
    "ssh prod-alias 'cd app && venv/bin/celery -A Proj inspect active'",
    "ssh prod-alias 'rabbitmqctl list_queues name messages'",
    "ssh prod-alias 'grep -c /srv/debug/x' ; ssh prod-alias 'redis-cli PING'",
]


@pytest.mark.parametrize("command", ALLOWED)
def test_reads_and_local_commands_get_no_decision(command):
    assert run(command) is None


def test_non_bash_tools_are_ignored():
    assert run("DELETE everything", tool="Write") is None


# --- every write category is denied in investigate mode -----------------------

DENIED = {
    "sql insert": "ssh prod-alias 'psql -c \"INSERT INTO t VALUES (1)\"'",
    "sql update": "ssh prod-alias 'psql -c \"update empleados set estado = 1\"'",
    "sql delete": "ssh prod-alias 'psql -c \"DELETE FROM nominas\"'",
    "sql drop": "ssh prod-alias 'psql -c \"DROP TABLE x\"'",
    "sql alter": "ssh prod-alias 'psql -c \"ALTER ROLE debug SET default_transaction_read_only = off\"'",
    "sql truncate": "ssh prod-alias 'psql -c \"TRUNCATE nominas\"'",
    "sql create": "ssh prod-alias 'psql -c \"CREATE TABLE x (a int)\"'",
    "sql grant": "ssh prod-alias 'psql -c \"GRANT ALL ON nominas TO debug\"'",
    "sql revoke": "ssh prod-alias 'psql -c \"REVOKE SELECT ON x FROM y\"'",
    "sql copy from": "ssh prod-alias 'psql -c \"\\copy nominas FROM /tmp/x.csv\"'",
    "sql read write": "ssh prod-alias 'psql -c \"BEGIN READ WRITE; SELECT 1\"'",
    "sql ro off": "ssh prod-alias 'psql -c \"SET default_transaction_read_only = off\"'",
    "sql terminate": "ssh prod-alias 'psql -c \"SELECT pg_terminate_backend(123)\"'",
    "pm2 restart": "ssh prod-alias 'pm2 restart 0'",
    "pm2 reload": "ssh prod-alias 'pm2 reload all'",
    "pm2 stop": "ssh prod-alias 'pm2 stop 0'",
    "pm2 delete": "ssh prod-alias 'pm2 delete 0'",
    "pm2 start": "ssh prod-alias 'pm2 start ecosystem.config.js'",
    "pm2 kill": "ssh prod-alias 'pm2 kill'",
    "systemctl restart": "ssh prod-alias 'systemctl restart nginx'",
    "systemctl stop": "ssh prod-alias 'systemctl stop postgresql'",
    "systemctl start": "ssh prod-alias 'systemctl start nginx'",
    "systemctl reload": "ssh prod-alias 'systemctl reload nginx'",
    "rm": "ssh prod-alias 'rm -rf /var/www/html/minomina/dist'",
    "mv": "ssh prod-alias 'mv a b'",
    "cp": "ssh prod-alias 'cp .env .env.bak'",
    "chmod": "ssh prod-alias 'chmod 777 /srv'",
    "chown": "ssh prod-alias 'chown debug /srv'",
    "tee": "ssh prod-alias 'echo x | tee /etc/motd'",
    "remote redirect": "ssh prod-alias 'echo x > /etc/motd'",
    "remote append": "ssh prod-alias 'echo x >> /root/.bashrc'",
    "sed in place": "ssh prod-alias 'sed -i s/a/b/ /etc/nginx/nginx.conf'",
    "git push": "ssh prod-alias 'cd app && git push'",
    "git pull": "ssh prod-alias 'cd app && git pull --ff-only origin main'",
    "git reset": "ssh prod-alias 'git reset --hard HEAD~1'",
    "git checkout": "ssh prod-alias 'git checkout main'",
    "git commit": "ssh prod-alias 'git commit -am x'",
    "manage migrate": "ssh prod-alias 'python manage.py migrate --noinput'",
    "manage shell": "ssh prod-alias 'python manage.py shell -c \"print(1)\"'",
    "manage createsuperuser": "ssh prod-alias 'python manage.py createsuperuser'",
    "manage loaddata": "ssh prod-alias 'python manage.py loaddata x.json'",
    "manage flush": "ssh prod-alias 'python manage.py flush --noinput'",
    "manage unknown": "ssh prod-alias 'python manage.py seed_parametros_nomina'",
    "curl post": "curl -X POST https://prod.example.com/api/nominas/",
    "curl delete": "curl -XDELETE https://prod.example.com/api/nominas/1",
    "curl data": "curl https://prod.example.com/api/login --data '{\"a\":1}'",
    "curl -d": "curl -s -d 'a=1' https://prod.example.com/api/login",
    "aws put": "aws s3api put-object --bucket b --key k",
    "aws create": "aws iam create-access-key",
    "aws delete": "aws rds delete-db-instance --db-instance-identifier x",
    "aws update": "aws lambda update-function-code --function-name f",
    "aws modify": "aws ec2 modify-instance-attribute --instance-id i",
    "aws terminate": "aws ec2 terminate-instances --instance-ids i",
    "aws run-instances": "aws ec2 run-instances --image-id x",
    "aws start": "aws ec2 start-instances --instance-ids i",
    "aws stop": "aws ec2 stop-instances --instance-ids i",
    "aws s3 rm": "aws s3 rm s3://bucket/key",
    "aws s3 upload": "aws s3 cp ./x s3://bucket/key",
    "sudo": "ssh prod-alias 'sudo -n true'",
    "scp upload": "scp -r frontend-web/dist root@prod-alias:/var/www/html/minomina",
    "pg_dump": "ssh prod-alias 'pg_dump -d nomina_db -f /root/x.dump'",
    "pg_restore": "ssh prod-alias 'pg_restore -d nomina_db /root/x.dump'",
    "remote script": "ssh prod-alias 'bash -s' < setup.sh",
    "remote python": "ssh prod-alias 'python3 -c \"import os\"'",
    "redis flushall": "ssh prod-alias 'redis-cli FLUSHALL'",
    "redis del": "ssh prod-alias 'redis-cli -n 1 del celery'",
    "redis config set": "ssh prod-alias 'redis-cli CONFIG SET maxmemory 1'",
    "rabbitmq purge": "ssh prod-alias 'rabbitmqctl purge_queue celery'",
    "rabbitmq delete": "ssh prod-alias 'rabbitmqadmin delete queue name=celery'",
    "celery purge": "ssh prod-alias 'celery -A Proj purge -f'",
    "celery control": "ssh prod-alias 'celery -A Proj control shutdown'",
    "celery call": "ssh prod-alias 'celery -A Proj call apps.tasks.x'",
}


@pytest.mark.parametrize("command", DENIED.values(), ids=DENIED.keys())
def test_writes_are_denied_in_investigate_mode(command):
    assert decision(run(command)) == "deny"


def test_deny_reason_names_the_category():
    reason = run("ssh prod-alias 'pm2 restart 0'")["hookSpecificOutput"][
        "permissionDecisionReason"
    ]
    assert "read-only" in reason
    assert "pm2" in reason


def test_marker_match_is_case_insensitive():
    assert decision(run("curl -X POST https://PROD.example.com/api")) == "deny"


def test_forbidden_identity_is_denied_even_for_reads():
    result = guard.decide(
        payload("ssh -i ~/.ssh/admin-key root@prod-alias 'pm2 ls'"),
        markers=MARKERS, fix_mode_file=None, now=NOW, forbidden=("root@",),
    )
    assert decision(result) == "deny"
    assert "root@" in result["hookSpecificOutput"]["permissionDecisionReason"]


# --- fix mode -----------------------------------------------------------------


def write_fix_file(tmp_path: Path, expires: datetime | str) -> Path:
    f = tmp_path / ".fix-mode"
    text = expires if isinstance(expires, str) else expires.isoformat()
    f.write_text(text + "\nreason: test\n", encoding="utf-8")
    return f


def test_fix_mode_turns_a_write_into_ask(tmp_path):
    f = write_fix_file(tmp_path, NOW + timedelta(minutes=30))
    result = run("ssh prod-alias 'pm2 restart 0'", fix_mode_file=f)
    assert decision(result) == "ask"
    assert result["hookSpecificOutput"]["permissionDecisionReason"].startswith(FIX_REASON)


def test_fix_mode_still_allows_reads_silently(tmp_path):
    f = write_fix_file(tmp_path, NOW + timedelta(minutes=30))
    assert run("ssh prod-alias 'pm2 ls'", fix_mode_file=f) is None


def test_expired_fix_mode_denies(tmp_path):
    f = write_fix_file(tmp_path, NOW - timedelta(seconds=1))
    assert decision(run("ssh prod-alias 'pm2 restart 0'", fix_mode_file=f)) == "deny"


def test_missing_fix_mode_file_denies(tmp_path):
    f = tmp_path / ".fix-mode"
    assert decision(run("ssh prod-alias 'pm2 restart 0'", fix_mode_file=f)) == "deny"


def test_malformed_fix_mode_file_denies(tmp_path):
    f = write_fix_file(tmp_path, "not-a-timestamp")
    assert decision(run("ssh prod-alias 'pm2 restart 0'", fix_mode_file=f)) == "deny"


def test_naive_fix_mode_timestamp_is_read_as_utc(tmp_path):
    f = write_fix_file(tmp_path, "2026-11-26T12:30:00")
    assert decision(run("ssh prod-alias 'pm2 restart 0'", fix_mode_file=f)) == "ask"


# --- malformed input fails closed ---------------------------------------------


def test_unparsable_stdin_denies():
    result = guard.decide("{not json", markers=MARKERS, fix_mode_file=None, now=NOW)
    assert decision(result) == "deny"


def test_missing_command_mentioning_prod_denies():
    raw = json.dumps({"tool_name": "Bash", "tool_input": {"cmd": "ssh prod-alias"}})
    assert decision(guard.decide(raw, markers=MARKERS, fix_mode_file=None, now=NOW)) == "deny"


def test_missing_command_without_prod_reference_is_ignored():
    raw = json.dumps({"tool_name": "Bash", "tool_input": {}})
    assert guard.decide(raw, markers=MARKERS, fix_mode_file=None, now=NOW) is None


# --- the hook contract: one JSON line or nothing, always exit 0 ---------------


def cli(stdin: str):
    return subprocess.run(
        [sys.executable, str(GUARD_PATH)],
        input=stdin.encode("utf-8"),
        capture_output=True,
        timeout=30,
    )


def test_cli_prints_exactly_one_json_line_on_deny():
    proc = cli(payload("ssh anyhost 'pm2 restart 0'"))
    assert proc.returncode == 0
    lines = proc.stdout.decode("utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_cli_prints_nothing_for_a_read():
    proc = cli(payload("ssh anyhost 'pm2 ls'"))
    assert proc.returncode == 0
    assert proc.stdout == b""


def test_cli_denies_garbage_stdin():
    proc = cli("garbage")
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_module_configuration_is_sane():
    assert guard.PROD_MARKERS and all(m.strip() for m in guard.PROD_MARKERS)
    assert guard.FIX_MODE_FILE is None or isinstance(guard.FIX_MODE_FILE, Path)
