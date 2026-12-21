"""Command-line entry point for the isolated Phase 8.2 secure laboratory."""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid

from backend.app.lab.secure import (
    laboratory_status,
    prepare_secure_workspace,
    run_secure_lab,
    verify_secure_backup,
)
from backend.app.lab.secure_workspace import workspace_for_cli
from backend.app.lab.workspace import LabError


def _print(value, stream=sys.stdout):
    json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
    stream.write('\n')


def _parser():
    parser = argparse.ArgumentParser(prog='backup-sentinel-secure-lab')
    parser.add_argument('--root', help='Optional phase82 directory under the repository .lab directory')
    subparsers = parser.add_subparsers(dest='command', required=True)
    subparsers.add_parser('prepare', help='Create fixtures, laboratory keys, TLS material and SQLite catalog')
    run = subparsers.add_parser('run', help='Run one bounded encrypted signed FTPS laboratory transfer')
    run.add_argument('--key', default='phase82-demo-001', help='Idempotency key for the one-shot request')
    run.add_argument(
        '--authorized',
        action='store_true',
        help='Explicit authorization for one small operation while RESOURCE-HOLD is active',
    )
    subparsers.add_parser('status', help='Read-only laboratory status; does not start a service')
    verify = subparsers.add_parser('verify', help='Re-verify and decrypt the latest or selected artifact')
    verify.add_argument('--backup-id', help='Artifact UUID to verify')
    return parser


def main(argv=None):
    os.umask(0o077)
    args = _parser().parse_args(argv)
    try:
        workspace = workspace_for_cli(args.root)
        if args.command == 'prepare':
            result = prepare_secure_workspace(workspace)
        elif args.command == 'run':
            result = run_secure_lab(workspace, key=args.key, authorized=args.authorized)
        elif args.command == 'verify':
            backup_id = uuid.UUID(args.backup_id) if args.backup_id else None
            result = verify_secure_backup(workspace, backup_id=backup_id)
        else:
            result = laboratory_status(workspace)
        _print(result)
        return 0
    except LabError as error:
        _print(
            {
                'status': 'ERROR',
                'code': error.code,
                'message': error.message,
                'details': error.details,
            },
            stream=sys.stderr,
        )
        return 2 if error.code in {'hold_active', 'lab_busy'} else 1
    except ValueError as error:
        _print({'status': 'ERROR', 'code': 'invalid_argument', 'message': str(error)}, stream=sys.stderr)
        return 1
    except OSError as error:
        _print({'status': 'ERROR', 'code': 'filesystem_error', 'message': str(error)}, stream=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
