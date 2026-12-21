"""Phase 9.2 MariaDB logical backup and recovery CLI."""
from __future__ import annotations

import argparse
import json
import os
import sys

from backend.app.core.errors import APIError
from backend.app.lab.database_engine import (
    create_database_job,
    create_database_recovery_request,
    database_status,
    execute_database_recovery,
    inspect_database_lab,
    list_database_artifacts,
    prepare_database_lab,
    read_database_report,
    reconcile_database_lab,
    run_database_backup,
)
from backend.app.lab.database_tools import (
    CONSISTENCY,
    ENGINE,
    EXPORT_FORMAT,
    dependency_report,
    load_database_config,
)
from backend.app.lab.database_workspace import workspace_for_cli
from backend.app.lab.secure import verify_final_artifact
from backend.app.lab.workspace import LabError


def _parser():
    parser = argparse.ArgumentParser(prog='backup-sentinel-phase92')
    parser.add_argument('--root', help='Optional phase92 directory under the repository .lab directory')
    subparsers = parser.add_subparsers(dest='command', required=True)

    prepare = subparsers.add_parser('prepare', help='Prepare fixtures, keys and the isolated Phase 9.2 catalog')
    prepare.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    subparsers.add_parser('deps', help='Read-only MariaDB/tool dependency report')
    subparsers.add_parser('limits', help='Read-only Phase 9.2 limits report')
    subparsers.add_parser('config', help='Validate and summarize the database configuration without connecting')
    subparsers.add_parser('status', help='Read-only Phase 9.2 status')
    subparsers.add_parser('artifacts', help='List Phase 9.2 database artifacts')

    create = subparsers.add_parser('create-job', help='Create or reuse one LOCAL_LAB database backup job')
    create.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    backup = subparsers.add_parser('backup', help='Execute one logical MariaDB backup')
    backup.add_argument('--job-id', required=True)
    backup.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    request = subparsers.add_parser('request', help='Create an authorized logical database recovery request')
    request.add_argument('--artifact-id', required=True)
    request.add_argument('--destination')
    request.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    execute = subparsers.add_parser('execute', help='Execute one independent logical database recovery')
    execute.add_argument('--request-id', required=True)
    execute.add_argument('--source-stopped', action='store_true', help='Attest that the source MariaDB is stopped')
    execute.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    report = subparsers.add_parser('report', help='Read one Phase 9.2 report')
    report.add_argument('--identifier', required=True)

    inspect = subparsers.add_parser('inspect', help='Read one Phase 9.2 checkpoint')
    inspect.add_argument('--job-id')
    inspect.add_argument('--request-id')

    verify = subparsers.add_parser('verify', help='Re-verify the stored encrypted database package without MariaDB')
    verify.add_argument('--artifact-id', required=True)

    subparsers.add_parser('reconcile', help='Reconcile artifact recovery state from requests')
    return parser


def _print(value, stream=None):
    stream = stream or sys.stdout
    json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
    stream.write('\n')


def _limits(workspace):
    limits = workspace.limits
    return {
        'status': 'OK',
        'phase': '9.2',
        'engine': ENGINE,
        'export_format': EXPORT_FORMAT,
        'consistency': CONSISTENCY,
        'limits': {
            'max_source_bytes': limits.max_source_bytes,
            'max_files': limits.max_files,
            'max_lab_bytes': limits.max_lab_bytes,
            'timeout_seconds': limits.timeout_seconds,
            'max_dump_bytes': limits.max_dump_bytes,
            'max_dump_uncompressed_bytes': limits.max_dump_uncompressed_bytes,
            'max_tables': limits.max_tables,
            'max_rows': limits.max_rows,
        },
        'one_operation_at_a_time': True,
        'physical_stage_b': 'BLOCKED_PENDING_AUTHORIZATION',
    }


def _config_summary(workspace):
    config = load_database_config(workspace, require_options=True, require_tools=True)
    return {
        'status': 'OK',
        'phase': '9.2',
        'engine': config.engine_version,
        'export_format': EXPORT_FORMAT,
        'consistency': CONSISTENCY,
        'source': {
            'database': config.source.database,
            'host': config.source.host,
            'port': config.source.port,
            'endpoint_sha256': config.source.instance_sha256(),
            'options_file': str(config.source.options_file.relative_to(workspace.root)),
        },
        'recovery': {
            'database': config.recovery.database,
            'host': config.recovery.host,
            'port': config.recovery.port,
            'endpoint_sha256': config.recovery.instance_sha256(),
            'options_file': str(config.recovery.options_file.relative_to(workspace.root)),
        },
        'endpoints_isolated': True,
        'credentials_disclosed': False,
        'physical_stage_b': 'BLOCKED_PENDING_AUTHORIZATION',
    }


def main(argv=None):
    os.umask(0o077)
    args = _parser().parse_args(argv)
    try:
        workspace = workspace_for_cli(args.root)
        if args.command == 'prepare':
            result = prepare_database_lab(workspace, authorized=args.authorized)
        elif args.command == 'deps':
            result = dependency_report(workspace)
        elif args.command == 'limits':
            result = _limits(workspace)
        elif args.command == 'config':
            result = _config_summary(workspace)
        elif args.command == 'create-job':
            result = create_database_job(workspace, authorized=args.authorized)
        elif args.command == 'backup':
            result = run_database_backup(workspace, job_id=args.job_id, authorized=args.authorized)
        elif args.command == 'request':
            result = create_database_recovery_request(
                workspace,
                artifact_id=args.artifact_id,
                destination=args.destination,
                authorized=args.authorized,
            )
        elif args.command == 'execute':
            result = execute_database_recovery(
                workspace,
                request_id=args.request_id,
                source_stopped=args.source_stopped,
                authorized=args.authorized,
            )
        elif args.command == 'report':
            result = read_database_report(workspace, identifier=args.identifier)
        elif args.command == 'inspect':
            result = inspect_database_lab(workspace, request_id=args.request_id, job_id=args.job_id)
        elif args.command == 'verify':
            verification = verify_final_artifact(workspace, args.artifact_id)
            result = {
                'status': 'VERIFIED',
                'phase': '9.2',
                'artifact_id': args.artifact_id,
                'manifest': {
                    'backup_id': verification.manifest['backup_id'],
                    'kind': verification.manifest['kind'],
                    'database': verification.manifest['database'],
                    'artifact': verification.manifest['artifact'],
                },
                'maria_connected': False,
            }
        elif args.command == 'reconcile':
            result = reconcile_database_lab(workspace)
        elif args.command == 'artifacts':
            result = list_database_artifacts(workspace)
        else:
            result = database_status(workspace)
        _print(result)
        failed = isinstance(result, dict) and result.get('status') in {'FAILED', 'ERROR'}
        return 1 if failed else 0
    except LabError as error:
        _print(
            {
                'status': 'ERROR',
                'phase': '9.2',
                'code': error.code,
                'message': error.message,
                'details': error.details,
            },
            stream=sys.stderr,
        )
        return 2 if error.code in {'hold_active', 'lab_busy'} else 1
    except APIError as error:
        _print(
            {'status': 'ERROR', 'phase': '9.2', 'code': error.code, 'message': error.message, 'details': error.details},
            stream=sys.stderr,
        )
        return 1
    except (ValueError, OSError) as error:
        _print({'status': 'ERROR', 'phase': '9.2', 'code': 'invalid_argument', 'message': str(error)}, stream=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
