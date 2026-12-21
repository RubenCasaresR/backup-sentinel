"""Command line entry point for the bounded NEUBOX FTPS receiver."""

from __future__ import annotations

import argparse
import json
import os
import sys

from .worker import execute_cli_command


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="backup-sentinel-neubox", description="NEUBOX FTPS receiver worker")
    parser.add_argument("--config", required=True, help="Path to the private receiver JSON configuration")
    parser.add_argument(
        "command",
        choices=("settings-check", "once", "status", "verify-local"),
        help="One-shot receiver operation",
    )
    return parser


def main(argv=None) -> int:
    os.umask(0o077)
    args = _parser().parse_args(argv)
    code, payload = execute_cli_command(args.command, args.config)
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
