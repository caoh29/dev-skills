"""Centralized defaults, regexes, timeouts, ports, verdicts, and Mac SSH constants."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

PACKAGE_DIR = Path(__file__).resolve().parent
WORKFLOW_DIR = PACKAGE_DIR.parent
REPO_ROOT = WORKFLOW_DIR.parent
RUN_CARD_SCRIPT = WORKFLOW_DIR / "run_card.py"
DEFAULT_CONFIG = WORKFLOW_DIR / "projects.yaml"
SUITES_DIR = WORKFLOW_DIR / "suites"
DEFAULT_WIKI_ROOT = "C:/Users/crono/GIT/appxcale/llm-wiki"

PROJECT_PREFIXES: tuple[tuple[str, str], ...] = (
    ("reckn-", "reckn"),
    ("mi-nomina-", "nomina"),
    ("nomina-", "nomina"),
    ("buyer-", "buyer"),
)

PROJECT_CHOICES = ("reckn", "nomina", "buyer")
RUNTIME_CHOICES = ("agy", "opencode", "claude-max", "claude-pro")
PLAN_RUNTIME_CHOICES = ("claude-max", "claude-pro", "agy", "opencode")
E2E_RUNTIME_CHOICES = ("agy", "claude-max", "claude-pro", "opencode")
EFFORT_CHOICES = ("low", "medium", "high", "xhigh", "max")

DEFAULT_SIMULATOR = "iPhone 17 Pro"
DEFAULT_ODOO_STAGE = "In Review"
DEFAULT_DJANGO_PORT = 8000
METRO_PORT = 8081
MAC_METRO_PORTS: dict[str, int] = {
    "customer-expo": 8081,
    "reckn-host-app": 8082,
    "888buyer-frontend": 8083,
}
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
SCREENSHOT_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
VIDEO_EXTS = frozenset({".mp4", ".mov"})
DEFAULT_DEMO_DAYS = 7
DEFAULT_DEMO_MAX_SHOTS = 4
DEMO_ROLE_ORDER: tuple[str, ...] = (
    "Entertainer",
    "Organizer",
    "Host / Venue",
    "Dashboard / Payouts",
    "Customer / General",
)
DISCORD_MESSAGE_LIMIT = 1950
DISCORD_BOT_TIMEOUT_SEC = 5
NOTIFY_WEBHOOK_TIMEOUT_SEC = 4
SIMULATOR_LOCK_POLL_SEC = 3.0

HYDRATE_ENV_FILES: tuple[str, ...] = (
    ".env",
    "backend-django/.env",
    "frontend-web/.env",
)
HYDRATE_VENV_DIRS: tuple[str, ...] = (
    "env",
    "venv",
    "backend-django/venv",
)
WORKTREE_JUNCTION_SUBPATHS: tuple[str, ...] = (
    *HYDRATE_VENV_DIRS,
    "node_modules",
    "frontend-web/node_modules",
)

MAC_ENV_PREFIX = 'export LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8 PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"'
# Force SSH for GitHub over non-interactive SSH so macOS Keychain (-25308) is bypassed.
GIT_SSH_REWRITE = "git -c url.git@github.com:.insteadOf=https://github.com/"
MAC_KEYCHAIN_UNLOCK = (
    "(security show-keychain-info ~/Library/Keychains/login.keychain-db >/dev/null 2>&1 "
    "|| security unlock-keychain ~/Library/Keychains/login.keychain-db)"
)

DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
BRANCH_LINE_RE = re.compile(r"(?im)^Branch:\s*`?([A-Za-z0-9._/-]+)`?(.*)$")
BASE_LINE_RE = re.compile(r"(?im)^Base:\s*(.*)$")
VERDICT_RE = re.compile(r"(?im)^E2E\s+VERDICT\s*:\s*([A-Z_]+)(.*)$")
FAILED_STEP_RE = re.compile(r"(?im)^FAILED\s+STEP\s*:\s*(.+)$")
FOLLOW_UPS_RE = re.compile(r"(?im)^FOLLOW-UPS\s*:\s*(.+)$")
LEFTOVERS_RE = re.compile(r"(?im)^LEFTOVERS\s*:\s*(.+)$")
ODOO_NOTE_RE = re.compile(r"(?im)^#{2,4}\s*Odoo(?:\s+note)?\s*\n+(.+?)(?=\n#{1,4}\s|\n```|\Z)", re.DOTALL)
E2E_SCENARIO_RE = re.compile(r"(?im)^##\s*E2E\s+scenario\s*\n+(.+?)(?=\n##\s|\Z)", re.DOTALL)
VENV_ACTIVATE_RE = re.compile(r"\.\s+\.\\([^\s;]+activate\.ps1)", re.IGNORECASE)
RUNSERVER_PORT_RE = re.compile(r"\brunserver(?:\s+(?:[\d.\[\]:A-Za-z-]+:)?(\d+))?")
TRACK_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
DEMO_VIDEOS_DIR_RE = re.compile(r"^demo-(\d{4}-\d{2}-\d{2})-videos$")

FAILING_CHECK_CONCLUSIONS = frozenset({
    "FAILURE",
    "ERROR",
    "TIMED_OUT",
    "CANCELLED",
    "ACTION_REQUIRED",
    "STARTUP_FAILURE",
})
PENDING_CHECK_STATUSES = frozenset({
    "QUEUED",
    "IN_PROGRESS",
    "PENDING",
    "WAITING",
    "REQUESTED",
})
PENDING_CHECK_CONCLUSIONS = frozenset({"", "PENDING"})

DEV_SERVICES: dict[str, dict[str, Any]] = {
    "reckn": {
        "default": ["api", "worker", "beat"],
        "aliases": {
            "backend": ["api", "worker", "beat"],
            "all": ["api", "worker", "beat", "dashboard"],
        },
        "services": {
            "api": {
                "repo": "reckn-backend",
                "subdir": "",
                "docker": True,
                "venv": r"env\Scripts\activate.ps1",
                "migrate": "python manage.py migrate",
                "cmd": "python manage.py runserver 0.0.0.0:8000",
            },
            "worker": {
                "repo": "reckn-backend",
                "subdir": "",
                "docker": True,
                "venv": r"env\Scripts\activate.ps1",
                "cmd": "python -m celery -A Reckn worker --pool=solo --loglevel=INFO",
            },
            "beat": {
                "repo": "reckn-backend",
                "subdir": "",
                "docker": True,
                "venv": r"env\Scripts\activate.ps1",
                "cmd": "python -m celery -A Reckn beat --loglevel=INFO",
            },
            "dashboard": {
                "repo": "dashboard",
                "subdir": "",
                "docker": False,
                "cmd": "pnpm start",
            },
        },
    },
    "nomina": {
        "default": ["backend", "frontend"],
        "aliases": {"all": ["backend", "frontend"]},
        "services": {
            "backend": {
                "repo": "mi-nomina",
                "subdir": "backend-django",
                "docker": True,
                "venv": r"venv\Scripts\activate.ps1",
                "migrate": "python manage.py migrate",
                "cmd": "python manage.py runserver",
            },
            "frontend": {
                "repo": "mi-nomina",
                "subdir": "frontend-web",
                "docker": False,
                "cmd": "pnpm dev",
            },
        },
    },
    "buyer": {
        "default": ["backend", "web"],
        "aliases": {"all": ["backend", "web"]},
        "services": {
            "backend": {
                "repo": "888buyer-backend",
                "subdir": "",
                "docker": False,
                "cmd": "pnpm dev",
            },
            "web": {
                "repo": "888buyer-web",
                "subdir": "",
                "docker": False,
                "cmd": "pnpm dev",
            },
        },
    },
}


class CardError(RuntimeError):
    """User-facing operational error."""
