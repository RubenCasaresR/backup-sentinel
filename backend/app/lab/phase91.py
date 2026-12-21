"""Phase 9.1 one-shot physical recovery CLI for isolated LOCAL_LAB evidence."""
from __future__ import annotations

import argparse
import json
import os
import sys

from backend.app.core.errors import APIError
from backend.app.lab.recovery_engine import (
    create_recovery_request,
    execute_recovery,
    inspect_interrupted,
    list_artifacts,
    prepare_recovery_lab,
    read_report,
    reconcile,
    recovery_status,
    verify_recovery,
)
from backend.app.lab.recovery_workspace import workspace_for_cli
from backend.app.lab.workspace import LabError


def _parser():
    parser = argparse.ArgumentParser(prog='backup-sentinel-phase91')
    parser.add_argument('--root', help='Optional phase91 directory under the repository .lab directory')
    subparsers = parser.add_subparsers(dest='command', required=True)

    prepare = subparsers.add_parser('prepare', help='Copy encrypted evidence and recovery trust into the Phase 9.1 lab')
    prepare.add_argument('--source-root', help='Optional phase83 source directory; read only')
    prepare.add_argument('--artifact-id', help='Exact encrypted artifact identifier to copy')
    prepare.add_argument('--expected-sha256', help='Independently trusted ciphertext SHA-256')
    prepare.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    subparsers.add_parser('artifacts', help='List artifacts already present in the Phase 9.1 lab')

    request = subparsers.add_parser('request', help='Create an authorized physical recovery request')
    request.add_argument('--artifact-id', required=True)
    request.add_argument('--destination', help='Destination under restore/; defaults to a new restore/<uuid>')
    request.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    execute = subparsers.add_parser('execute', help='Execute one physical recovery request')
    execute.add_argument('--request-id', required=True)
    execute.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    run = subparsers.add_parser('run', help='Prepare, request and execute one physical recovery')
    run.add_argument('--source-root', help='Optional phase83 source directory; read only')
    run.add_argument('--artifact-id', required=True)
    run.add_argument('--expected-sha256', help='Independently trusted ciphertext SHA-256')
    run.add_argument('--destination', help='Destination under restore/; defaults to a new restore/<uuid>')
    run.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    verify = subparsers.add_parser('verify', help='Re-verify a completed physical recovery')
    verify.add_argument('--request-id', required=True)
    report = subparsers.add_parser('report', help='Read one recovery report')
    report.add_argument('--request-id', required=True)
    subparsers.add_parser('status', help='Read-only Phase 9.1 recovery status')
    subparsers.add_parser('inspect', help='Inspect interrupted recovery requests and evidence')
    subparsers.add_parser('reconcile', help='Read-only reconciliation of requests, reports and destinations')
    return parser


def _print(value, stream=None):
    stream = stream or sys.stdout
    json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
    stream.write('\n')


def main(argv=None):
    os.umask(0o077)
    args = _parser().parse_args(argv)
    try:
        workspace = workspace_for_cli(args.root)
        if args.command == 'prepare':
            result = prepare_recovery_lab(
                workspace,
                source_root=args.source_root,
                artifact_id=args.artifact_id,
                expected_sha256=args.expected_sha256,
                authorized=args.authorized,
            )
        elif args.command == 'artifacts':
            result = list_artifacts(workspace)
        elif args.command == 'request':
            result = create_recovery_request(
                workspace,
                artifact_id=args.artifact_id,
                destination=args.destination,
                authorized=args.authorized,
            )
        elif args.command == 'execute':
            result = execute_recovery(workspace, request_id=args.request_id, authorized=args.authorized)
        elif args.command == 'run':
            prepared = prepare_recovery_lab(
                workspace,
                source_root=args.source_root,
                artifact_id=args.artifact_id,
                expected_sha256=args.expected_sha256,
                authorized=args.authorized,
            )
            request = create_recovery_request(
                workspace,
                artifact_id=prepared['artifact']['id'],
                destination=args.destination,
                authorized=args.authorized,
            )
            executed = execute_recovery(workspace, request_id=request['id'], authorized=args.authorized)
            result = {'prepare': prepared, 'request': request, 'execute': executed}
        elif args.command == 'verify':
            result = verify_recovery(workspace, request_id=args.request_id)
        elif args.command == 'report':
            result = read_report(workspace, request_id=args.request_id)
        elif args.command == 'inspect':
            result = inspect_interrupted(workspace)
        elif args.command == 'reconcile':
            result = reconcile(workspace)
        else:
            result = recovery_status(workspace)
        _print(result)
        failed = False
        if args.command == 'execute':
            failed = result.get('status') == 'FAILED'
        elif args.command == 'run':
            failed = result.get('execute', {}).get('status') == 'FAILED'
        elif args.command == 'reconcile':
            failed = result.get('status') == 'ATTENTION'
        return 1 if failed else 0
    except LabError as error:
        _print(
            {
                'status': 'ERROR',
                'phase': '9.1',
                'code': error.code,
                'message': error.message,
                'details': error.details,
            },
            stream=sys.stderr,
        )
        return 2 if error.code in {'hold_active', 'lab_busy'} else 1
    except APIError as error:
        _print(
            {'status': 'ERROR', 'phase': '9.1', 'code': error.code, 'message': error.message, 'details': error.details},
            stream=sys.stderr,
        )
        return 1
    except (ValueError, OSError) as error:
        _print({'status': 'ERROR', 'phase': '9.1', 'code': 'invalid_argument', 'message': str(error)}, stream=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
