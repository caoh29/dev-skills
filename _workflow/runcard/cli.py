"""CLI subcommand dispatcher for `run-card`."""
from __future__ import annotations

import sys

from runcard.cli_args import build_parser
from runcard.commands.build import cmd_build
from runcard.commands.check_pr import cmd_check, cmd_pr
from runcard.commands.clean import cmd_clean
from runcard.commands.demo_e2e import cmd_demo_e2e
from runcard.commands.demo_pack import cmd_demo_pack
from runcard.commands.dev import cmd_dev
from runcard.commands.e2e_heal import cmd_e2e
from runcard.commands.fix import cmd_fix
from runcard.commands.go import cmd_go
from runcard.commands.ios import cmd_ios
from runcard.commands.plan import cmd_plan
from runcard.commands.ship import cmd_ship
from runcard.commands.status import cmd_status
from runcard.constants import CardError
from runcard.core.config import load_config


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    handlers = {
        "go": cmd_go, "e2e": cmd_e2e, "plan": cmd_plan, "build": cmd_build,
        "fix": cmd_fix, "check": cmd_check, "ios": cmd_ios, "dev": cmd_dev,
        "pr": cmd_pr, "ship": cmd_ship, "status": cmd_status, "clean": cmd_clean,
        "demo-pack": cmd_demo_pack, "demo-e2e": cmd_demo_e2e,
    }
    if args.command == "release-check":
        import release_check  # local sibling module

        rc_argv = ["--target", args.target, "--config", str(args.config)]
        if args.no_fetch:
            rc_argv.append("--no-fetch")
        return release_check.main(rc_argv)
    try:
        return handlers[args.command](args, cfg)
    except CardError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


__all__ = ["build_parser", "main"]
