"""Phase 9.2 MariaDB logical backup and independent local recovery orchestration."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import select

import backend.app.models  # noqa: F401 - registers every model on Base.metadata
from backend.app.core.errors import APIError
from backend.app.core.state_machine import (
    RESTORE_TRANSITIONS,
    allowed_targets,
    can_transition,
)
from backend.app.core.time import as_utc, utcnow
from backend.app.lab.database_secure import (
    DATABASE_DUMP_NAME,
    build_database_package,
    decrypt_database_package,
    prepare_bundle_directory,
)
from backend.app.lab.database_tools import (
    check_expected_inventory,
    destination_state,
    load_database_config,
    load_expected_fixture,
    preflight_source,
    routine_counts,
    run_functional_checks,
    run_import,
    run_inventory,
    stream_dump_to_gzip,
)
from backend.app.lab.database_workspace import (
    FIXTURE_DATABASE,
    Phase92DatabaseWorkspace,
    workspace_for_cli,
)
from backend.app.lab.secure import (
    DATABASE_ARTIFACT_OVERHEAD,
    _bootstrap_records,
    _open_workspace_database,
    _refresh_storage,
    ensure_keys,
    publish_final_artifact,
    verify_final_artifact,
)
from backend.app.lab.workspace import REPO_ROOT, LabError
from backend.app.models.entities import (
    BackupArtifact,
    BackupJob,
    DatabaseBackupMetadata,
    DatabaseRecoveryMetadata,
    RestoreRequest,
)
from backend.app.models.enums import (
    AuditOutcome,
    AuthenticityStatus,
    CatalogStatus,
    EncryptionStatus,
    ExecutionMode,
    JobStatus,
    JobType,
    RecoveryStatus,
    RestoreStatus,
    RestoreVerification,
    VerificationStatus,
)
from backend.app.security.auth import Principal
from backend.app.services import audit
from backend.app.services.simulation import transition_job, transition_restore

PHASE = '9.2'
SOURCE_AGENT_VERSION = '9.2'
ACTIVE_JOB = {JobStatus.RUNNING, JobStatus.ENCRYPTING, JobStatus.VERIFYING}
TERMINAL_JOB = {JobStatus.FAILED, JobStatus.CANCELLED}
TERMINAL_RESTORE = {
    RestoreStatus.COMPLETED,
    RestoreStatus.FAILED,
    RestoreStatus.BLOCKED,
    RestoreStatus.CANCELLED,
    RestoreStatus.REJECTED,
}
PRINCIPAL = Principal('phase92-cli')
FIXTURE_SOURCE = REPO_ROOT / 'backend' / 'app' / 'lab' / 'fixtures' / 'phase92_ventas_demo.sql'
FIXTURE_EXPECTED = REPO_ROOT / 'backend' / 'app' / 'lab' / 'fixtures' / 'phase92_ventas_demo.expected.json'


@contextmanager
def _session(workspace):
    engine, factory = _open_workspace_database(workspace)
    try:
        with factory() as session:
            yield session
    finally:
        engine.dispose()


def _iso(value):
    return as_utc(value).isoformat() if value is not None else None


def _checkpoint(workspace, identifier, status, *, stage, **details):
    payload = {
        'schema_version': 1,
        'phase': PHASE,
        'identifier': str(identifier),
        'status': status,
        'stage': stage,
        'updated_at': utcnow().isoformat(),
        **details,
    }
    workspace.write_json(workspace.checkpoints / f'{identifier}.json', payload)
    return payload


def _write_report(workspace, identifier, body):
    workspace.write_json(workspace.reports / f'{identifier}.json', body)


def _read_report(workspace, identifier):
    path = workspace.reports / f'{identifier}.json'
    if path.is_symlink() or not path.is_file():
        raise LabError('report_missing', 'The requested Phase 9.2 report does not exist')
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise LabError('report_invalid', 'The requested Phase 9.2 report is invalid') from error


def _copy_fixture(source, destination):
    source = Path(source)
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        if destination.is_symlink() or not destination.is_file():
            raise LabError('fixture_unsafe', 'The Phase 9.2 fixture path is missing or unsafe')
        if hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(destination.read_bytes()).digest():
            raise LabError('fixture_conflict', 'The Phase 9.2 fixture differs from the repository fixture')
        os.chmod(destination, 0o600)
        return False
    if source.is_symlink() or not source.is_file():
        raise LabError('fixture_missing', 'The repository Phase 9.2 fixture is missing or unsafe')
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with source.open('rb') as stream, os.fdopen(descriptor, 'wb') as output:
            shutil.copyfileobj(stream, output, length=64 * 1024)
            output.flush()
            os.fsync(output.fileno())
    finally:
        if destination.exists() and not destination.is_symlink():
            os.chmod(destination, 0o600)
    return True


def _example_config():
    return {
        'schema_version': 1,
        'engine': 'MariaDB',
        'engine_version': '10.11.x-local-lab',
        'source': {
            'host': '127.0.0.1',
            'port': 3306,
            'database': FIXTURE_DATABASE,
            'options_file': 'database-origin/client.cnf',
        },
        'recovery': {
            'host': '127.0.0.1',
            'port': 3307,
            'database': FIXTURE_DATABASE,
            'options_file': 'database-recovery/client.cnf',
        },
        'tools': {
            'mariadb': 'mariadb',
            'mariadb_dump': 'mariadb-dump',
        },
    }


def prepare_database_lab(workspace: Phase92DatabaseWorkspace | None = None, *, authorized=False):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    with workspace.exclusive_run():
        fixture_copied = _copy_fixture(FIXTURE_SOURCE, workspace.fixture_path)
        expected_copied = _copy_fixture(FIXTURE_EXPECTED, workspace.expected_inventory_path)
        if not workspace.example_config.exists():
            workspace.write_json(workspace.example_config, _example_config())
            os.chmod(workspace.example_config, 0o600)
        keys = ensure_keys(workspace)
        with _session(workspace) as session:
            _account, system, location = _bootstrap_records(session, workspace)
            system.authorized_directories = []
            system.database_references = [FIXTURE_DATABASE]
            system.description = workspace.system_description
            _refresh_storage(session, workspace, location)
            session.commit()
            return {
                'status': 'PREPARED',
                'phase': PHASE,
                'root': str(workspace.root),
                'database': str(workspace.database_path),
                'hold_active': workspace.hold_active(),
                'fixture': str(workspace.fixture_path.relative_to(workspace.root)),
                'expected_inventory': str(workspace.expected_inventory_path.relative_to(workspace.root)),
                'fixture_copied': fixture_copied or expected_copied,
                'keys': {
                    'signing_key_id': keys['signing_key_id'],
                    'encryption_key_id': keys['encryption_key_id'],
                    'private_origin_key_present': True,
                },
                'maria_instances_started': 0,
                'physical_stage_b': 'BLOCKED_PENDING_AUTHORIZATION',
                'limits': {
                    'max_dump_bytes': workspace.limits.max_dump_bytes,
                    'max_dump_uncompressed_bytes': workspace.limits.max_dump_uncompressed_bytes,
                    'max_tables': workspace.limits.max_tables,
                    'max_rows': workspace.limits.max_rows,
                },
            }


def _artifact_eligible(artifact):
    return (
        artifact.execution_mode is ExecutionMode.LOCAL_LAB
        and artifact.backup_type is JobType.DATABASE
        and artifact.encryption_status is EncryptionStatus.ENCRYPTED
        and artifact.authenticity_status is AuthenticityStatus.VERIFIED
        and artifact.verification_status is VerificationStatus.VERIFIED
        and artifact.catalog_status not in {CatalogStatus.INVALID, CatalogStatus.MISSING}
        and artifact.database_metadata is not None
    )


def _artifact_summary(artifact):
    metadata = artifact.database_metadata
    return {
        'id': str(artifact.id),
        'type': artifact.backup_type.value,
        'size_bytes': artifact.size_bytes,
        'sha256': artifact.sha256,
        'storage_reference': artifact.storage_reference,
        'encryption': artifact.encryption_status.value,
        'authenticity': artifact.authenticity_status.value,
        'verification': artifact.verification_status.value,
        'catalog': artifact.catalog_status.value,
        'recovery': artifact.recovery_status.value,
        'execution_mode': artifact.execution_mode.value,
        'database': None if metadata is None else {
            'engine': metadata.engine,
            'engine_version': metadata.engine_version,
            'logical_name': metadata.logical_database_name,
            'tables': metadata.tables,
            'rows': metadata.rows,
            'export_format': metadata.export_format,
            'consistency': metadata.consistency_method,
            'inventory_sha256': metadata.inventory_sha256,
        },
    }


def _job_summary(job):
    return {
        'id': str(job.id),
        'type': job.job_type.value,
        'status': job.status.value,
        'execution_mode': job.execution_mode.value,
        'artifact_id': str(job.backup_artifact_id) if job.backup_artifact_id else None,
        'requested_at': _iso(job.requested_at),
        'started_at': _iso(job.started_at),
        'finished_at': _iso(job.finished_at),
        'result': job.result,
    }


def _request_summary(request):
    metadata = request.database_recovery
    return {
        'id': str(request.id),
        'artifact_id': str(request.backup_artifact_id),
        'destination': request.authorized_destination,
        'status': request.status.value,
        'verification': request.verification_result.value,
        'execution_mode': request.execution_mode.value,
        'provenance': request.provenance,
        'requested_at': _iso(request.requested_at),
        'started_at': _iso(request.started_at),
        'completed_at': _iso(request.completed_at),
        'tables_restored': metadata.tables_restored if metadata else 0,
        'rows_restored': metadata.rows_restored if metadata else 0,
        'report': request.recovery_report_reference,
        'result': request.result,
        'failure_code': request.failure_code,
        'partial_database_retained': metadata.partial_database_retained if metadata else False,
    }


def _refresh_artifact_recovery(session, artifact):
    statuses = set(
        session.scalars(
            select(RestoreRequest.status).where(RestoreRequest.backup_artifact_id == artifact.id)
        ).all()
    )
    if RestoreStatus.COMPLETED in statuses:
        artifact.recovery_status = RecoveryStatus.COMPLETED
        artifact.catalog_status = CatalogStatus.RESTORED
    elif statuses & {RestoreStatus.REQUESTED, RestoreStatus.VALIDATING, RestoreStatus.READY, RestoreStatus.RUNNING}:
        artifact.recovery_status = RecoveryStatus.REQUESTED
    elif RestoreStatus.FAILED in statuses:
        artifact.recovery_status = RecoveryStatus.FAILED
    elif RestoreStatus.BLOCKED in statuses:
        artifact.recovery_status = RecoveryStatus.BLOCKED
    else:
        artifact.recovery_status = RecoveryStatus.NOT_REQUESTED


def _expected(workspace, inventory, routines):
    expected = load_expected_fixture(workspace)
    if expected.get('logical_database') != workspace.database_references[0]:
        raise LabError('database_expected_invalid', 'The expected fixture database identity is invalid')
    return check_expected_inventory(expected, inventory, routines)


def create_database_job(workspace: Phase92DatabaseWorkspace | None = None, *, authorized=False):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    config = load_database_config(workspace, require_options=False, require_tools=False)
    if config.source.database not in workspace.database_references:
        raise LabError('database_not_authorized', 'Only the Phase 9.2 fixture database is authorized')
    with workspace.exclusive_run():  # noqa: SIM117
        with _session(workspace) as session:
            _account, system, _location = _bootstrap_records(session, workspace)
            latest = session.scalar(
                select(BackupJob)
                .where(
                    BackupJob.job_type == JobType.DATABASE,
                    BackupJob.execution_mode == ExecutionMode.LOCAL_LAB,
                )
                .order_by(BackupJob.requested_at.desc())
                .limit(1)
            )
            if latest is not None and latest.status not in TERMINAL_JOB:
                return {**_job_summary(latest), 'reused': True, 'created': False}
            job = BackupJob(
                system_id=system.id,
                policy_id=None,
                job_type=JobType.DATABASE,
                status=JobStatus.REQUESTED,
                priority=50,
                attempts=0,
                execution_mode=ExecutionMode.LOCAL_LAB,
                is_demo=False,
            )
            session.add(job)
            session.flush()
            audit.record(
                session,
                PRINCIPAL,
                'lab.database.backup.requested',
                'backup_job',
                job.id,
                request_id=str(job.id),
                details={
                    'phase': PHASE,
                    'execution_mode': ExecutionMode.LOCAL_LAB.value,
                    'database': config.source.database,
                    'hold_active': workspace.hold_active(),
                },
            )
            session.commit()
            session.refresh(job)
            _checkpoint(workspace, job.id, 'REQUESTED', stage='REQUESTED')
            return {**_job_summary(job), 'reused': False, 'created': True}


def _failure_report(workspace, identifier, *, code, message, stage, started_at):
    body = {
        'schema_version': 1,
        'phase': PHASE,
        'status': 'FAILED',
        'backup_id': str(identifier),
        'failure': {'code': code, 'message': message[:500], 'stage': stage},
        'timing': {'started_at': _iso(started_at), 'completed_at': utcnow().isoformat()},
        'execution_mode': ExecutionMode.LOCAL_LAB.value,
        'limitations': [
            'Logical MariaDB LOCAL_LAB evidence only; enterprise recovery is not claimed.',
            'No failed operation is reported as successful.',
        ],
    }
    _write_report(workspace, identifier, body)
    _checkpoint(workspace, identifier, 'FAILED', stage=stage, code=code)
    return body


def _cleanup_plain(run_dir):
    plain = Path(run_dir) / 'plain'
    if plain.exists():
        shutil.rmtree(plain, ignore_errors=True)


def run_database_backup(workspace: Phase92DatabaseWorkspace | None = None, *, job_id, authorized=False):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    try:
        job_uuid = uuid.UUID(job_id)
    except (TypeError, ValueError) as error:
        raise LabError('invalid_job_id', 'The database backup job identifier must be a UUID') from error
    with workspace.exclusive_run():  # noqa: SIM117
        with _session(workspace) as session:
            job = session.get(BackupJob, job_uuid)
            if job is None:
                raise LabError('job_not_found', 'The database backup job was not found')
            if job.job_type is not JobType.DATABASE or job.execution_mode is not ExecutionMode.LOCAL_LAB:
                raise LabError('job_type_unsupported', 'The job is not a LOCAL_LAB database backup')
            if job.status is JobStatus.COMPLETED and job.backup_artifact_id:
                artifact = session.get(BackupArtifact, job.backup_artifact_id)
                if artifact is not None:
                    return {**_job_summary(job), 'artifact': _artifact_summary(artifact), 'reused': True, 'executed': False}
            if job.status in TERMINAL_JOB:
                raise LabError('job_not_retryable', 'A terminal database backup job cannot be executed again')
            if job.status in ACTIVE_JOB:
                raise LabError('backup_interrupted', 'An interrupted database backup requires inspection and a new job')
            if job.status not in {JobStatus.REQUESTED, JobStatus.QUEUED}:
                raise LabError('job_not_ready', 'The database backup job is not in a startable state')
            config = load_database_config(workspace, require_options=True, require_tools=True)
            if config.source.database not in workspace.database_references:
                raise LabError('database_not_authorized', 'The source database is not authorized for Phase 9.2')
            _account, _system, location = _bootstrap_records(session, workspace)
            backup_id = str(job.id)
            started_wall = utcnow()
            stage = 'PREFLIGHT'
            run_dir = None
            verify_target = None
            try:
                if job.status is JobStatus.REQUESTED:
                    transition_job(session, job, JobStatus.QUEUED)
                transition_job(session, job, JobStatus.RUNNING)
                job.result = None
                _checkpoint(workspace, job.id, 'RUNNING', stage='PREFLIGHT', job_id=str(job.id))
                audit.record(
                    session,
                    PRINCIPAL,
                    'lab.database.backup.started',
                    'backup_job',
                    job.id,
                    request_id=str(job.id),
                    details={'phase': PHASE, 'database': config.source.database, 'hold_active': workspace.hold_active()},
                )
                session.commit()
                preflight = preflight_source(workspace, config)
                inventory_before = run_inventory(workspace, config.source, config.tools)
                routines_before = routine_counts(workspace, config.source, config.tools)
                before_summary = _expected(workspace, inventory_before, routines_before)
                stage = 'EXPORTING'
                _checkpoint(
                    workspace,
                    job.id,
                    'RUNNING',
                    stage=stage,
                    tables=before_summary['tables'],
                    rows=before_summary['rows'],
                )
                run_dir, plain_dir, _bundle_dir = prepare_bundle_directory(workspace, backup_id)
                dump_path = plain_dir / DATABASE_DUMP_NAME
                dump_info = stream_dump_to_gzip(workspace, config, dump_path)
                if not dump_info['has_create_table']:
                    raise LabError('database_dump_empty', 'The database dump contains no table definition')
                inventory_after = run_inventory(workspace, config.source, config.tools)
                routines_after = routine_counts(workspace, config.source, config.tools)
                if inventory_after != inventory_before or routines_after != routines_before:
                    raise LabError('database_changed_during_export', 'The source database changed during the logical export')
                after_summary = _expected(workspace, inventory_after, routines_after)
                stage = 'EXPORTED'
                _checkpoint(
                    workspace,
                    job.id,
                    'RUNNING',
                    stage=stage,
                    dump_size_bytes=dump_info['compressed_size_bytes'],
                    expanded_size_bytes=dump_info['uncompressed_size_bytes'],
                    tables=after_summary['tables'],
                    rows=after_summary['rows'],
                )
                transition_job(session, job, JobStatus.ENCRYPTING)
                session.commit()
                stage = 'ENCRYPTING'
                keys = ensure_keys(workspace)
                package = build_database_package(
                    workspace,
                    backup_id=backup_id,
                    job_id=job.id,
                    system_id=job.system_id,
                    config=config,
                    preflight=preflight,
                    inventory=inventory_after,
                    routines=routines_after,
                    dump_info=dump_info,
                    keys=keys,
                    plain_dir=plain_dir,
                )
                _cleanup_plain(run_dir)
                transition_job(session, job, JobStatus.TRANSFERRING)
                session.commit()
                stage = 'PUBLISHING'
                _checkpoint(workspace, job.id, 'RUNNING', stage=stage, backup_id=backup_id)
                final_dir = publish_final_artifact(
                    workspace,
                    package.bundle_dir,
                    package.manifest_path,
                    package.manifest_signature_path,
                    backup_id,
                    max_bytes=workspace.limits.max_dump_bytes + DATABASE_ARTIFACT_OVERHEAD,
                )
                verify_final_artifact(workspace, backup_id)
                transition_job(session, job, JobStatus.VERIFYING)
                session.commit()
                stage = 'VERIFYING'
                verify_target = workspace.verification / f'{backup_id}-database-verify-{uuid.uuid4().hex[:8]}'
                decrypted = decrypt_database_package(
                    workspace,
                    final_dir,
                    final_dir / 'secure-manifest.json',
                    final_dir / 'secure-manifest.sig',
                    target_dir=verify_target,
                    expected_backup_id=backup_id,
                )
                if decrypted.secure_manifest['database'] != package.manifest_body['database']:
                    raise LabError('database_manifest_mismatch', 'The stored database manifest differs from the exported manifest')
                shutil.rmtree(verify_target, ignore_errors=True)
                verify_target = None
                database = decrypted.secure_manifest['database']
                artifact = BackupArtifact(
                    id=uuid.UUID(backup_id),
                    system_id=job.system_id,
                    hosting_account_id=_account.id,
                    storage_location_id=location.id,
                    backup_type=JobType.DATABASE,
                    agent_identity=f'local-lab-agent/{workspace.agent_version}',
                    size_bytes=decrypted.secure_manifest['artifact']['size_bytes'],
                    sha256=decrypted.secure_manifest['artifact']['sha256'],
                    encryption_status=EncryptionStatus.ENCRYPTED,
                    authenticity_status=AuthenticityStatus.VERIFIED,
                    verification_status=VerificationStatus.VERIFIED,
                    catalog_status=CatalogStatus.VERIFIED,
                    recovery_status=RecoveryStatus.NOT_REQUESTED,
                    storage_reference=f'{backup_id}/payload.age',
                    manifest_version=workspace.agent_version,
                    key_id=decrypted.secure_manifest['encryption']['key_id'],
                    manifest_valid=True,
                    physical_expected=False,
                    last_verified_at=utcnow(),
                    execution_mode=ExecutionMode.LOCAL_LAB,
                    is_demo=False,
                )
                session.add(artifact)
                session.flush()
                metadata = DatabaseBackupMetadata(
                    artifact_id=artifact.id,
                    engine=database['engine'],
                    engine_version=database['engine_version'],
                    logical_database_name=database['logical_name'],
                    export_format=database['export_format'],
                    consistency_method=database['consistency'],
                    source_instance_sha256=database['source_instance_sha256'],
                    dump_size_bytes=decrypted.secure_manifest['plaintext']['dump_size_bytes'],
                    dump_sha256=decrypted.secure_manifest['plaintext']['dump_sha256'],
                    dump_uncompressed_size_bytes=decrypted.secure_manifest['plaintext']['dump_uncompressed_size_bytes'],
                    dump_uncompressed_sha256=decrypted.secure_manifest['plaintext']['dump_uncompressed_sha256'],
                    inventory_sha256=database['inventory_sha256'],
                    tables=database['tables'],
                    rows=database['rows'],
                    objects=database['objects'],
                    manifest_reference=f'{backup_id}/secure-manifest.json',
                    is_demo=False,
                )
                session.add(metadata)
                job.backup_artifact_id = artifact.id
                _refresh_storage(session, workspace, location)
                transition_job(session, job, JobStatus.COMPLETED)
                job.result = 'logical_database_backup_verified'
                completed_wall = utcnow()
                duration = round(max(completed_wall.timestamp() - started_wall.timestamp(), 0.0), 3)
                _refresh_artifact_recovery(session, artifact)
                audit.record(
                    session,
                    PRINCIPAL,
                    'lab.database.backup.completed',
                    'backup_artifact',
                    artifact.id,
                    request_id=str(job.id),
                    details={
                        'phase': PHASE,
                        'job_id': str(job.id),
                        'tables': database['tables'],
                        'rows': database['rows'],
                        'dump_size_bytes': decrypted.secure_manifest['plaintext']['dump_size_bytes'],
                        'ciphertext_sha256': artifact.sha256,
                        'verification': 'VERIFIED',
                    },
                )
                session.commit()
                report = {
                    'schema_version': 1,
                    'phase': PHASE,
                    'status': 'COMPLETED',
                    'backup_id': backup_id,
                    'job_id': str(job.id),
                    'system_id': str(job.system_id),
                    'execution_mode': ExecutionMode.LOCAL_LAB.value,
                    'provenance': ExecutionMode.LOCAL_LAB.value,
                    'database': database,
                    'source': {
                        'logical_name': config.source.database,
                        'engine_version': config.engine_version,
                        'endpoint_sha256': config.source.instance_sha256(),
                    },
                    'package': {
                        'ciphertext_size_bytes': decrypted.secure_manifest['artifact']['size_bytes'],
                        'ciphertext_sha256': decrypted.secure_manifest['artifact']['sha256'],
                        'manifest_sha256': package.manifest_sha256,
                        'dump_size_bytes': decrypted.secure_manifest['plaintext']['dump_size_bytes'],
                        'dump_sha256': decrypted.secure_manifest['plaintext']['dump_sha256'],
                        'dump_uncompressed_size_bytes': decrypted.secure_manifest['plaintext']['dump_uncompressed_size_bytes'],
                        'dump_uncompressed_sha256': decrypted.secure_manifest['plaintext']['dump_uncompressed_sha256'],
                    },
                    'verification': {
                        'signature': 'VERIFIED',
                        'authenticity': 'VERIFIED',
                        'encryption': 'VERIFIED',
                        'dump_integrity': 'VERIFIED',
                        'inventory_sha256': database['inventory_sha256'],
                        'tables': database['tables'],
                        'rows': database['rows'],
                        'objects': database['objects'],
                        'preflight': preflight,
                    },
                    'timing': {
                        'started_at': _iso(started_wall),
                        'completed_at': _iso(completed_wall),
                        'duration_seconds': duration,
                    },
                    'limits': {
                        'max_dump_bytes': workspace.limits.max_dump_bytes,
                        'max_dump_uncompressed_bytes': workspace.limits.max_dump_uncompressed_bytes,
                        'max_tables': workspace.limits.max_tables,
                        'max_rows': workspace.limits.max_rows,
                    },
                    'source_independence': {
                        'source_repository_required': False,
                        'source_repository_accessed': False,
                        'origin_private_key_required_for_recovery': False,
                    },
                    'limitations': [
                        'Logical MariaDB LOCAL_LAB evidence only; enterprise recovery is not claimed.',
                        'Stage B physical validation remains blocked until explicit authorization.',
                    ],
                }
                _write_report(workspace, backup_id, report)
                _checkpoint(workspace, backup_id, 'COMPLETED', stage='COMPLETED', job_id=str(job.id))
                if run_dir is not None:
                    shutil.rmtree(run_dir, ignore_errors=True)
                return {
                    **report,
                    'artifact': _artifact_summary(artifact),
                    'reused': False,
                    'executed': True,
                }
            except Exception as error:
                code = getattr(error, 'code', type(error).__name__)
                message = getattr(error, 'message', str(error))
                if verify_target is not None:
                    shutil.rmtree(verify_target, ignore_errors=True)
                if run_dir is not None:
                    _cleanup_plain(run_dir)
                session.rollback()
                failed_job = session.get(BackupJob, job_uuid)
                if failed_job is not None and failed_job.status not in {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}:
                    failed_job.status = JobStatus.FAILED
                    failed_job.finished_at = utcnow()
                    failed_job.result = f'failed:{code}'[:500]
                audit.record(
                    session,
                    PRINCIPAL,
                    'lab.database.backup.failed',
                    'backup_job',
                    job_uuid,
                    request_id=str(job_uuid),
                    outcome=AuditOutcome.FAILURE,
                    details={'phase': PHASE, 'code': code, 'stage': stage},
                )
                session.commit()
                _failure_report(workspace, backup_id, code=code, message=message, stage=stage, started_at=started_wall)
                raise


def create_database_recovery_request(
    workspace: Phase92DatabaseWorkspace | None = None,
    *,
    artifact_id,
    destination=None,
    authorized=False,
):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    try:
        artifact_uuid = uuid.UUID(artifact_id)
    except (TypeError, ValueError) as error:
        raise LabError('invalid_artifact_id', 'The artifact identifier must be a UUID') from error
    config = load_database_config(workspace, require_options=False, require_tools=False)
    destination = destination or f'recovery/{config.recovery.database}'
    if destination != f'recovery/{config.recovery.database}':
        raise LabError('recovery_destination_invalid', 'The only authorized database recovery destination is recovery/<database>')
    with workspace.exclusive_run():  # noqa: SIM117
        with _session(workspace) as session:
            artifact = session.get(BackupArtifact, artifact_uuid)
            if artifact is None:
                raise LabError('artifact_not_found', 'The database backup artifact is not registered')
            if not _artifact_eligible(artifact):
                raise LabError('artifact_not_recoverable', 'The artifact is not an eligible LOCAL_LAB database backup')
            existing = session.scalar(
                select(RestoreRequest)
                .where(
                    RestoreRequest.backup_artifact_id == artifact.id,
                    RestoreRequest.authorized_destination == destination,
                )
                .order_by(RestoreRequest.requested_at.desc())
                .limit(1)
            )
            if existing is not None:
                if existing.status is RestoreStatus.COMPLETED:
                    return {**_request_summary(existing), 'reused': True, 'executed': False}
                if existing.status is RestoreStatus.FAILED:
                    metadata = session.scalar(
                        select(DatabaseRecoveryMetadata).where(DatabaseRecoveryMetadata.request_id == existing.id)
                    )
                    if metadata is None or metadata.partial_database_retained:
                        raise LabError('destination_requires_cleanup', 'A failed database recovery cannot be retried until the destination is cleaned')
                else:
                    return {**_request_summary(existing), 'reused': True, 'executed': False}
            request = RestoreRequest(
                backup_artifact_id=artifact.id,
                authorized_destination=destination,
                status=RestoreStatus.REQUESTED,
                requested_at=utcnow(),
                verification_result=RestoreVerification.PENDING,
                files_restored=0,
                bytes_restored=0,
                provenance=ExecutionMode.LOCAL_LAB.value,
                execution_mode=ExecutionMode.LOCAL_LAB,
                is_demo=False,
            )
            session.add(request)
            session.flush()
            session.add(
                DatabaseRecoveryMetadata(
                    request_id=request.id,
                    destination_database=config.recovery.database,
                    destination_instance_sha256=config.recovery.instance_sha256(),
                    engine_version=config.engine_version,
                    tables_restored=0,
                    rows_restored=0,
                    inventory_sha256=None,
                    functional_checks_passed=0,
                    import_completed=False,
                    partial_database_retained=False,
                    report_reference=None,
                    is_demo=False,
                )
            )
            _refresh_artifact_recovery(session, artifact)
            audit.record(
                session,
                PRINCIPAL,
                'lab.database.recovery.requested',
                'restore_request',
                request.id,
                request_id=str(request.id),
                details={
                    'phase': PHASE,
                    'artifact_id': str(artifact.id),
                    'destination': destination,
                    'mode': ExecutionMode.LOCAL_LAB.value,
                    'hold_active': workspace.hold_active(),
                },
            )
            session.commit()
            session.refresh(request)
            _checkpoint(workspace, request.id, 'REQUESTED', stage='REQUESTED', artifact_id=str(artifact.id))
            return {**_request_summary(request), 'reused': False, 'executed': False}


def _recovery_report(*, request, artifact, config, database, verification, timing, source_stopped):
    return {
        'schema_version': 1,
        'phase': PHASE,
        'status': 'COMPLETED',
        'request_id': str(request.id),
        'artifact_id': str(artifact.id),
        'destination': request.authorized_destination,
        'destination_database': config.recovery.database,
        'destination_endpoint_sha256': config.recovery.instance_sha256(),
        'execution_mode': ExecutionMode.LOCAL_LAB.value,
        'provenance': ExecutionMode.LOCAL_LAB.value,
        'source_stopped_attested': source_stopped,
        'source_independence': {
            'source_database_contacted': False,
            'source_repository_required': False,
            'source_repository_accessed': False,
            'origin_private_key_required_for_recovery': False,
        },
        'database': database,
        'verification': verification,
        'timing': timing,
        'limitations': [
            'Logical MariaDB LOCAL_LAB recovery only; enterprise application recovery is not claimed.',
            'The original source database was stopped by explicit operator attestation and was not contacted.',
        ],
    }


def _fail_recovery(
    workspace,
    session,
    request_uuid,
    *,
    code,
    message,
    stage,
    started_wall,
    imported,
):
    session.rollback()
    request = session.get(RestoreRequest, request_uuid)
    if request is not None:
        if request.status not in {RestoreStatus.COMPLETED, RestoreStatus.FAILED, RestoreStatus.CANCELLED, RestoreStatus.REJECTED}:
            request.status = RestoreStatus.FAILED
            request.verification_result = RestoreVerification.FAILED
            request.failure_code = code[:80]
            request.result = f'failed:{code}'[:500]
            request.completed_at = utcnow()
        metadata = request.database_recovery
        if metadata is not None:
            metadata.import_completed = False
            metadata.partial_database_retained = bool(imported)
            metadata.report_reference = f'reports/{request.id}.json'
        artifact = session.get(BackupArtifact, request.backup_artifact_id)
        if artifact is not None:
            _refresh_artifact_recovery(session, artifact)
        audit.record(
            session,
            PRINCIPAL,
            'lab.database.recovery.failed',
            'restore_request',
            request.id,
            request_id=str(request.id),
            outcome=AuditOutcome.FAILURE,
            details={'phase': PHASE, 'code': code, 'stage': stage, 'partial_database_retained': bool(imported)},
        )
        session.commit()
        body = {
            'schema_version': 1,
            'phase': PHASE,
            'status': 'FAILED',
            'request_id': str(request.id),
            'backup_id': str(request.backup_artifact_id),
            'failure': {'code': code, 'message': message[:500], 'stage': stage},
            'partial_database_retained': bool(imported),
            'timing': {'started_at': _iso(started_wall), 'completed_at': utcnow().isoformat()},
            'execution_mode': ExecutionMode.LOCAL_LAB.value,
            'limitations': ['A failed or partial logical import is never reported as successful.'],
        }
        _write_report(workspace, request.id, body)
        _checkpoint(workspace, request.id, 'FAILED', stage=stage, code=code, partial_database_retained=bool(imported))
    return request


def _complete_database_restore(session, request, artifact):
    if not can_transition(RESTORE_TRANSITIONS, request.status, RestoreStatus.COMPLETED):
        raise APIError(
            409,
            'invalid_restore_transition',
            f'Cannot transition restore request from {request.status.value} to completed',
            {'allowed': allowed_targets(RESTORE_TRANSITIONS, request.status)},
        )
    if artifact is None or not _artifact_eligible(artifact):
        raise APIError(409, 'artifact_not_recoverable', 'A database recovery cannot complete without a verified LOCAL_LAB database artifact')
    request.verification_result = RestoreVerification.VERIFIED
    request.status = RestoreStatus.COMPLETED
    request.completed_at = utcnow()
    session.flush()
    return request


def execute_database_recovery(
    workspace: Phase92DatabaseWorkspace | None = None,
    *,
    request_id,
    source_stopped=False,
    authorized=False,
):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    if source_stopped is not True:
        raise LabError('source_stopped_attestation_required', 'Recovery requires explicit --source-stopped operator attestation')
    try:
        request_uuid = uuid.UUID(request_id)
    except (TypeError, ValueError) as error:
        raise LabError('invalid_request_id', 'The recovery request identifier must be a UUID') from error
    config = load_database_config(workspace, require_options=True, require_tools=True)
    with workspace.exclusive_run():  # noqa: SIM117
        with _session(workspace) as session:
            request = session.get(RestoreRequest, request_uuid)
            if request is None:
                raise LabError('request_not_found', 'The database recovery request was not found')
            if request.execution_mode is not ExecutionMode.LOCAL_LAB or request.provenance != ExecutionMode.LOCAL_LAB.value:
                raise LabError('recovery_provenance_required', 'Only LOCAL_LAB database recovery is enabled')
            if request.status is RestoreStatus.COMPLETED:
                return {**_request_summary(request), 'reused': True, 'executed': False}
            if request.status in TERMINAL_RESTORE:
                raise LabError('request_not_retryable', 'A terminal database recovery request cannot be executed again')
            if request.status is RestoreStatus.RUNNING:
                raise LabError('recovery_interrupted', 'An interrupted RUNNING request requires inspection and a new request')
            if request.status not in {RestoreStatus.REQUESTED, RestoreStatus.READY}:
                raise LabError('request_not_ready', 'The database recovery request is not in a startable state')
            artifact = session.get(BackupArtifact, request.backup_artifact_id)
            if artifact is None or not _artifact_eligible(artifact):
                raise LabError('artifact_not_recoverable', 'The artifact is not an eligible LOCAL_LAB database backup')
            if request.authorized_destination != f'recovery/{config.recovery.database}':
                raise LabError('recovery_destination_mismatch', 'The recovery destination does not match the configured recovery endpoint')
            started_wall = utcnow()
            stage = 'VALIDATING'
            imported = False
            decrypt_target = None
            try:
                if request.status is RestoreStatus.REQUESTED:
                    transition_restore(session, request, RestoreStatus.VALIDATING)
                request.started_at = started_wall
                session.commit()
                _checkpoint(workspace, request.id, 'VALIDATING', stage='VALIDATING', artifact_id=str(artifact.id))
                audit.record(
                    session,
                    PRINCIPAL,
                    'lab.database.recovery.started',
                    'restore_request',
                    request.id,
                    request_id=str(request.id),
                    details={
                        'phase': PHASE,
                        'artifact_id': str(artifact.id),
                        'destination': request.authorized_destination,
                        'hold_active': workspace.hold_active(),
                        'source_stopped_attested': True,
                    },
                )
                session.commit()
                final_dir = workspace.repository / str(artifact.id)
                stored = verify_final_artifact(workspace, artifact.id)
                manifest = stored.manifest
                if (
                    manifest['artifact']['sha256'] != artifact.sha256
                    or manifest['artifact']['size_bytes'] != artifact.size_bytes
                    or manifest['backup_id'] != str(artifact.id)
                ):
                    raise LabError('artifact_metadata_mismatch', 'The signed artifact metadata does not match the recovery catalog')
                backup_metadata = artifact.database_metadata
                recovery_metadata = request.database_recovery
                if recovery_metadata is None:
                    raise LabError('database_recovery_metadata_missing', 'The database recovery metadata is missing')
                if backup_metadata is None or manifest['database'] != {
                    'engine': backup_metadata.engine,
                    'engine_version': backup_metadata.engine_version,
                    'logical_name': backup_metadata.logical_database_name,
                    'source_instance_sha256': backup_metadata.source_instance_sha256,
                    'export_format': backup_metadata.export_format,
                    'consistency': backup_metadata.consistency_method,
                    'tables': backup_metadata.tables,
                    'rows': backup_metadata.rows,
                    'objects': backup_metadata.objects,
                    'inventory_sha256': backup_metadata.inventory_sha256,
                }:
                    raise LabError('database_metadata_mismatch', 'The signed database metadata does not match the catalog')
                stage = 'DECRYPTING'
                decrypt_target = workspace.staging / f'decrypt-{request.id}-{uuid.uuid4().hex[:8]}'
                decrypted = decrypt_database_package(
                    workspace,
                    final_dir,
                    final_dir / 'secure-manifest.json',
                    final_dir / 'secure-manifest.sig',
                    target_dir=decrypt_target,
                    expected_backup_id=str(artifact.id),
                )
                inner = decrypted.inner_manifest
                if inner['backup_id'] != str(artifact.id) or inner['database'] != manifest['database']:
                    raise LabError('database_manifest_mismatch', 'The decrypted database identity does not match the signed package')
                if inner['database']['logical_name'] != config.recovery.database:
                    raise LabError('database_schema_renaming_unsupported', 'The logical database name differs from the recovery endpoint')
                if request.status is RestoreStatus.VALIDATING:
                    transition_restore(session, request, RestoreStatus.READY)
                stage = 'READY'
                _checkpoint(workspace, request.id, 'READY', stage='READY', destination=request.authorized_destination)
                audit.record(
                    session,
                    PRINCIPAL,
                    'lab.database.recovery.signature_verified',
                    'restore_request',
                    request.id,
                    request_id=str(request.id),
                    details={
                        'phase': PHASE,
                        'ciphertext_sha256': manifest['artifact']['sha256'],
                        'signing_key_id': manifest['signing']['key_id'],
                    },
                )
                session.commit()
                stage = 'DESTINATION_CHECK'
                _checkpoint(workspace, request.id, 'READY', stage=stage, destination=request.authorized_destination)
                destination_state(workspace, config)
                transition_restore(session, request, RestoreStatus.RUNNING)
                session.commit()
                stage = 'IMPORTING'
                _checkpoint(workspace, request.id, 'RUNNING', stage=stage, destination=request.authorized_destination)
                run_import(workspace, config, decrypted.dump_path)
                imported = True
                stage = 'VERIFYING'
                _checkpoint(workspace, request.id, 'RUNNING', stage=stage, destination=request.authorized_destination)
                restored_inventory = run_inventory(workspace, config.recovery, config.tools)
                restored_routines = routine_counts(workspace, config.recovery, config.tools)
                if restored_inventory != inner['inventory']:
                    raise LabError('recovered_inventory_mismatch', 'The recovered database inventory does not match the signed inventory')
                restored_summary = _expected(workspace, restored_inventory, restored_routines)
                expected = load_expected_fixture(workspace)
                functional = run_functional_checks(workspace, config.recovery, config.tools, expected['expected']['functional'])
                if not all(item['passed'] for item in functional):
                    raise LabError('functional_check_failed', 'A read-only database functional check failed after recovery')
                recovery_metadata.tables_restored = restored_summary['tables']
                recovery_metadata.rows_restored = restored_summary['rows']
                recovery_metadata.inventory_sha256 = inner['database']['inventory_sha256']
                recovery_metadata.functional_checks_passed = len(functional)
                recovery_metadata.import_completed = True
                recovery_metadata.partial_database_retained = False
                recovery_metadata.report_reference = f'reports/{request.id}.json'
                request.files_restored = restored_summary['tables']
                request.bytes_restored = inner['dump']['uncompressed_size_bytes']
                request.result = 'logical_database_recovery_verified'
                request.failure_code = None
                request.recovery_report_reference = f'reports/{request.id}.json'
                if request.status is RestoreStatus.RUNNING:
                    _complete_database_restore(session, request, artifact)
                _refresh_artifact_recovery(session, artifact)
                session.commit()
                completed_wall = utcnow()
                duration = round(max(completed_wall.timestamp() - started_wall.timestamp(), 0.0), 3)
                report = _recovery_report(
                    request=request,
                    artifact=artifact,
                    config=config,
                    database={
                        **inner['database'],
                        'tables_restored': restored_summary['tables'],
                        'rows_restored': restored_summary['rows'],
                        'inventory_match': True,
                        'functional_checks': functional,
                    },
                    verification={
                        'signature': 'VERIFIED',
                        'authenticity': 'VERIFIED',
                        'decryption': 'VERIFIED',
                        'dump_integrity': 'VERIFIED',
                        'inventory': 'VERIFIED',
                        'functional_checks': 'VERIFIED',
                        'logical_recovery': 'VERIFIED',
                        'application_recovery': 'NOT_CLAIMED',
                    },
                    timing={
                        'started_at': _iso(started_wall),
                        'completed_at': _iso(completed_wall),
                        'duration_seconds': duration,
                    },
                    source_stopped=True,
                )
                _write_report(workspace, request.id, report)
                _checkpoint(workspace, request.id, 'COMPLETED', stage='COMPLETED', destination=request.authorized_destination)
                return {**_request_summary(request), 'verification': 'VERIFIED', 'reused': False, 'executed': True}
            except Exception as error:
                code = getattr(error, 'code', type(error).__name__)
                message = getattr(error, 'message', str(error))
                if decrypt_target is not None:
                    shutil.rmtree(decrypt_target, ignore_errors=True)
                _fail_recovery(
                    workspace,
                    session,
                    request_uuid,
                    code=code,
                    message=message,
                    stage=stage,
                    started_wall=started_wall,
                    imported=imported,
                )
                raise
            finally:
                if decrypt_target is not None:
                    shutil.rmtree(decrypt_target, ignore_errors=True)


def database_status(workspace: Phase92DatabaseWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    status = {
        'status': 'OK',
        'phase': PHASE,
        'root': str(workspace.root),
        'hold_active': workspace.hold_active(),
        'database_exists': workspace.database_path.is_file(),
        'usage_bytes': workspace.usage_bytes(),
        'maria_instances_started': 0,
        'physical_stage_b': 'BLOCKED_PENDING_AUTHORIZATION',
        'limits': {
            'max_dump_bytes': workspace.limits.max_dump_bytes,
            'max_dump_uncompressed_bytes': workspace.limits.max_dump_uncompressed_bytes,
            'max_tables': workspace.limits.max_tables,
            'max_rows': workspace.limits.max_rows,
        },
    }
    if not workspace.database_path.is_file():
        return {**status, 'backups': 0, 'recoveries': 0}
    with _session(workspace) as session:
        status['backups'] = len(session.scalars(select(BackupArtifact).where(BackupArtifact.backup_type == JobType.DATABASE)).all())
        status['recoveries'] = len(session.scalars(select(RestoreRequest)).all())
        latest_artifact = session.scalar(
            select(BackupArtifact).where(BackupArtifact.backup_type == JobType.DATABASE).order_by(BackupArtifact.created_at.desc()).limit(1)
        )
        latest_request = session.scalar(select(RestoreRequest).order_by(RestoreRequest.requested_at.desc()).limit(1))
        status['latest_artifact'] = _artifact_summary(latest_artifact) if latest_artifact else None
        status['latest_recovery'] = _request_summary(latest_request) if latest_request else None
    return status


def list_database_artifacts(workspace: Phase92DatabaseWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    if not workspace.database_path.is_file():
        return {'status': 'OK', 'phase': PHASE, 'artifacts': [], 'count': 0}
    with _session(workspace) as session:
        artifacts = session.scalars(
            select(BackupArtifact).where(BackupArtifact.backup_type == JobType.DATABASE).order_by(BackupArtifact.created_at.desc())
        ).all()
        return {
            'status': 'OK',
            'phase': PHASE,
            'artifacts': [{**_artifact_summary(artifact), 'eligible_for_local_recovery': _artifact_eligible(artifact)} for artifact in artifacts],
            'count': len(artifacts),
        }


def inspect_database_lab(workspace: Phase92DatabaseWorkspace | None = None, *, request_id=None, job_id=None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    identifier = request_id or job_id
    if identifier is None:
        raise LabError('identifier_required', 'A request or job identifier is required')
    path = workspace.checkpoints / f'{identifier}.json'
    if not path.is_file():
        raise LabError('checkpoint_missing', 'The requested Phase 9.2 checkpoint does not exist')
    try:
        checkpoint = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise LabError('checkpoint_invalid', 'The requested Phase 9.2 checkpoint is invalid') from error
    result = {'status': 'OK', 'phase': PHASE, 'checkpoint': checkpoint}
    if request_id is not None:
        with _session(workspace) as session:
            request = session.get(RestoreRequest, uuid.UUID(str(request_id)))
            result['request'] = _request_summary(request) if request else None
    return result


def reconcile_database_lab(workspace: Phase92DatabaseWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    if not workspace.database_path.is_file():
        return {'status': 'OK', 'phase': PHASE, 'reconciled': 0}
    with _session(workspace) as session:
        artifacts = session.scalars(select(BackupArtifact).where(BackupArtifact.backup_type == JobType.DATABASE)).all()
        for artifact in artifacts:
            _refresh_artifact_recovery(session, artifact)
        session.commit()
        return {'status': 'OK', 'phase': PHASE, 'reconciled': len(artifacts)}


def read_database_report(workspace: Phase92DatabaseWorkspace | None = None, *, identifier):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    return _read_report(workspace, identifier)
