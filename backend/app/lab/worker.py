"""One-shot LOCAL_LAB backup worker.

This module is intentionally not wired to an HTTP route. It opens its own
isolated administrative database, reads only the Phase 8.1 fixture workspace and
performs one bounded backup at a time.
"""
from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select

import backend.app.models  # noqa: F401 - registers every model on Base.metadata
from backend.app.core.time import as_utc, utcnow
from backend.app.db.base import Base
from backend.app.db.session import (
    create_engine_for,
    create_session_factory,
    ensure_sqlite_parent,
)
from backend.app.lab.archive import (
    build_archive,
    utc_text,
    verify_archive,
    verify_published,
    write_manifest,
)
from backend.app.lab.workspace import LabError, LabWorkspace, workspace_for_cli
from backend.app.models.entities import (
    BackupArtifact,
    BackupJob,
    HostingAccount,
    JobQueueItem,
    StorageLocation,
    System,
)
from backend.app.models.enums import (
    AccountStatus,
    AuthenticityStatus,
    AutomationTaskType,
    CatalogStatus,
    ConnectionProtocol,
    Criticality,
    EncryptionStatus,
    ExecutionMode,
    JobStatus,
    JobType,
    QueueJobStatus,
    RecoveryStatus,
    StorageStatus,
    StorageType,
    SystemStatus,
    SystemType,
    VerificationStatus,
)
from backend.app.security.auth import Principal
from backend.app.services import audit
from backend.app.services.queue import JobQueueService
from backend.app.services.simulation import transition_job

LAB_PRINCIPAL = Principal('local-lab')
LAB_AGENT = 'local-lab/8.1'
ACCOUNT_NAME = 'Laboratorio local Fase 8.1'
SYSTEM_NAME = 'Sistema de prueba Fase 8.1'
STORAGE_NAME = 'Repositorio local Fase 8.1'
RUN_PREFIX = 'local-lab:phase81:'


@dataclass(frozen=True)
class LabQueueSettings:
    automation_worker_concurrency: int = 1
    automation_lease_seconds: int = 300
    automation_max_attempts: int = 1
    automation_retry_cap_seconds: int = 0


QUEUE_SETTINGS = LabQueueSettings()


def _open_workspace_database(workspace: LabWorkspace):
    workspace.ensure_layout()
    ensure_sqlite_parent(workspace.database_url)
    engine = create_engine_for(workspace.database_url)
    Base.metadata.create_all(engine)
    if workspace.database_path.exists():
        os.chmod(workspace.database_path, 0o600)
    return engine, create_session_factory(engine)


def _bootstrap_records(session, workspace: LabWorkspace):
    account = session.scalar(
        select(HostingAccount).where(
            HostingAccount.name == ACCOUNT_NAME,
            HostingAccount.provider == 'LOCAL_LAB',
        )
    )
    if account is None:
        account = HostingAccount(
            name=ACCOUNT_NAME,
            provider='LOCAL_LAB',
            host='127.0.0.1',
            connection_protocol=ConnectionProtocol.SFTP,
            credentials_reference='local-lab://no-credentials',
            status=AccountStatus.ACTIVE,
            is_demo=False,
        )
        session.add(account)
        session.flush()
    system = session.scalar(
        select(System).where(
            System.hosting_account_id == account.id,
            System.name == SYSTEM_NAME,
        )
    )
    if system is None:
        system = System(
            hosting_account_id=account.id,
            name=SYSTEM_NAME,
            domain='fase81.lab.invalid',
            system_type=SystemType.APPLICATION,
            description='Sistema ficticio, local y aislado para la demostracion fisica de Fase 8.1.',
            authorized_directories=['source'],
            database_references=[],
            criticality=Criticality.LOW,
            status=SystemStatus.ACTIVE,
            is_demo=False,
        )
        session.add(system)
        session.flush()
    location = session.scalar(
        select(StorageLocation).where(StorageLocation.name == STORAGE_NAME)
    )
    if location is None:
        location = StorageLocation(
            name=STORAGE_NAME,
            storage_type=StorageType.LOCAL,
            root_alias='phase81',
            location_reference='repository',
            configured_capacity_bytes=workspace.limits.max_lab_bytes,
            total_bytes=workspace.limits.max_lab_bytes,
            available_bytes=workspace.limits.max_lab_bytes,
            used_bytes=0,
            backup_bytes=0,
            reserved_bytes=0,
            minimum_free_bytes=0,
            warning_percent=75,
            critical_percent=90,
            block_percent=95,
            capacity_verified=True,
            status=StorageStatus.AVAILABLE,
            is_primary=True,
            read_only=False,
            operation_mode=ExecutionMode.LOCAL_LAB,
            last_checked_at=utcnow(),
            last_capacity_at=utcnow(),
            is_demo=False,
        )
        session.add(location)
        session.flush()
    else:
        location.storage_type = StorageType.LOCAL
        location.root_alias = 'phase81'
        location.location_reference = 'repository'
        location.operation_mode = ExecutionMode.LOCAL_LAB
        location.configured_capacity_bytes = workspace.limits.max_lab_bytes
        location.total_bytes = workspace.limits.max_lab_bytes
        location.is_primary = True
        location.is_demo = False
        location.last_checked_at = utcnow()
    _refresh_storage(session, workspace, location)
    session.flush()
    return account, system, location


def _refresh_storage(session, workspace: LabWorkspace, location: StorageLocation):
    usage = workspace.usage_bytes()
    total = workspace.limits.max_lab_bytes
    used = min(usage, total)
    backup_bytes = session.scalar(
        select(func.coalesce(func.sum(BackupArtifact.size_bytes), 0)).where(
            BackupArtifact.storage_location_id == location.id
        )
    ) or 0
    location.configured_capacity_bytes = total
    location.total_bytes = total
    location.used_bytes = used
    location.available_bytes = max(total - used, 0)
    location.backup_bytes = int(backup_bytes)
    location.reserved_bytes = 0
    location.minimum_free_bytes = 0
    location.capacity_verified = True
    location.status = StorageStatus.FULL if used >= total * 95 // 100 else StorageStatus.AVAILABLE
    location.last_checked_at = utcnow()
    location.last_capacity_at = utcnow()
    location.last_error = None


def _queue(session):
    return JobQueueService(session, QUEUE_SETTINGS)


def _request_id(key):
    return f'lab:{key}'[:64]


def _summary(workspace: LabWorkspace, *, status, backup_id, job_id, queue_id, system_id, artifact=None, manifest=None, idempotent=False, report_reference=None):
    result = {
        'status': status,
        'mode': 'LOCAL_LAB',
        'encryption': 'NOT_ENCRYPTED',
        'idempotent': idempotent,
        'backup_id': str(backup_id) if backup_id else None,
        'job_id': str(job_id) if job_id else None,
        'queue_item_id': str(queue_id) if queue_id else None,
        'system_id': str(system_id) if system_id else None,
        'artifact_id': str(artifact.id) if artifact else None,
        'archive': None,
        'manifest': None,
        'report': report_reference,
    }
    if artifact is not None:
        result['archive'] = {
            'reference': artifact.storage_reference,
            'size_bytes': artifact.size_bytes,
            'sha256': artifact.sha256,
            'path': str((workspace.repository / Path(artifact.storage_reference)).relative_to(workspace.root)),
        }
        result['manifest'] = str((workspace.repository / Path(artifact.storage_reference).parent / 'manifest.json').relative_to(workspace.root))
    if manifest is not None:
        result['verification'] = {
            'passed': bool(manifest.get('verification', {}).get('passed')),
            'files_compared': manifest.get('verification', {}).get('files_compared'),
            'restore_test': manifest.get('verification', {}).get('restore_test'),
            'extraction_reference': manifest.get('verification', {}).get('extraction_reference'),
        }
    return result


def prepare_workspace(workspace: LabWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    scan = workspace.ensure_fixture()
    engine, factory = _open_workspace_database(workspace)
    try:
        with factory() as session:
            _, system, location = _bootstrap_records(session, workspace)
            session.commit()
            return {
                'status': 'PREPARED',
                'root': str(workspace.root.relative_to(workspace.root.parent)),
                'database': str(workspace.database_path.relative_to(workspace.root)),
                'system_id': str(system.id),
                'storage_location_id': str(location.id),
                'fixture_files': len(scan.files),
                'fixture_bytes': scan.total_bytes,
                'hold_active': workspace.hold_active(),
                'limits': {
                    'max_source_bytes': workspace.limits.max_source_bytes,
                    'max_files': workspace.limits.max_files,
                    'max_lab_bytes': workspace.limits.max_lab_bytes,
                    'timeout_seconds': workspace.limits.timeout_seconds,
                },
            }
    finally:
        engine.dispose()


def _find_request(session, key):
    return session.scalar(
        select(JobQueueItem).where(JobQueueItem.idempotency_key == RUN_PREFIX + key)
    )


def _validate_lab_item(item):
    if item.task_type != AutomationTaskType.BACKUP_FILES:
        raise LabError('invalid_lab_task', 'The laboratory run is not a files backup request')
    if item.payload.get('execution_mode') != ExecutionMode.LOCAL_LAB.value:
        raise LabError('invalid_lab_mode', 'The laboratory request is not marked LOCAL_LAB')
    if item.is_simulated:
        raise LabError('invalid_lab_item', 'A laboratory request cannot be marked simulated')
    if not item.real_operations_blocked:
        raise LabError('real_operations_not_blocked', 'The laboratory request must keep REAL operations blocked')


def _completed_summary(session, workspace, item):
    job = session.get(BackupJob, item.backup_job_id) if item.backup_job_id else None
    if job is None or job.status != JobStatus.COMPLETED:
        raise LabError('completed_job_inconsistent', 'The completed queue item has no completed backup job')
    artifact = session.get(BackupArtifact, job.backup_artifact_id) if job.backup_artifact_id else None
    if artifact is None:
        raise LabError('completed_job_inconsistent', 'The completed backup job has no artifact')
    if artifact.execution_mode != ExecutionMode.LOCAL_LAB or artifact.encryption_status != EncryptionStatus.NOT_ENCRYPTED:
        raise LabError('completed_job_inconsistent', 'The completed artifact does not match the LOCAL_LAB contract')
    reference = workspace.safe_relative(artifact.storage_reference)
    archive_path = workspace.repository / Path(reference)
    repository = workspace.repository.resolve()
    resolved = archive_path.resolve()
    if repository not in resolved.parents:
        raise LabError('artifact_path_escape', 'The completed artifact is outside the laboratory repository')
    final_dir = archive_path.parent
    manifest = verify_published(workspace, final_dir, artifact.id)
    archive = manifest['archive']
    if archive['sha256'] != artifact.sha256 or archive['size_bytes'] != artifact.size_bytes:
        raise LabError('completed_artifact_mismatch', 'The completed artifact does not match the published archive')
    report_reference = f'reports/{artifact.id}.json'
    return _summary(
        workspace,
        status='COMPLETED',
        backup_id=artifact.id,
        job_id=job.id,
        queue_id=item.id,
        system_id=job.system_id,
        artifact=artifact,
        manifest=manifest,
        idempotent=True,
        report_reference=report_reference,
    )


def _create_request(session, workspace, system, key):
    existing = _find_request(session, key)
    now = utcnow()
    if existing is not None:
        _validate_lab_item(existing)
        if existing.status == QueueJobStatus.COMPLETED:
            return existing, True
        if existing.status == QueueJobStatus.RUNNING:
            if existing.lease_expires_at is not None and as_utc(existing.lease_expires_at) > now:
                raise LabError('lab_busy', 'The idempotent laboratory run is already active')
            _queue(session).expire_lease(existing, now)
            session.commit()
            return existing, False
        if existing.status == QueueJobStatus.QUEUED:
            return existing, False
        raise LabError('run_not_retryable', 'The idempotent laboratory run finished without a reusable artifact')
    job = BackupJob(
        system_id=system.id,
        job_type=JobType.FILES,
        status=JobStatus.REQUESTED,
        priority=50,
        attempts=0,
        execution_mode=ExecutionMode.LOCAL_LAB,
        is_demo=False,
    )
    session.add(job)
    session.flush()
    transition_job(session, job, JobStatus.QUEUED)
    item = _queue(session).enqueue(
        AutomationTaskType.BACKUP_FILES,
        RUN_PREFIX + key,
        system_id=system.id,
        priority=50,
        max_attempts=1,
        retry_base_seconds=0,
        retry_cap_seconds=0,
        payload={'execution_mode': ExecutionMode.LOCAL_LAB.value, 'run_key': key},
        backup_job_id=job.id,
        is_simulated=False,
        real_operations_blocked=True,
        is_demo=False,
    )
    audit.record(
        session,
        LAB_PRINCIPAL,
        'lab.backup.requested',
        'backup_job',
        job.id,
        request_id=_request_id(key),
        details={'queue_item_id': str(item.id), 'system_id': str(system.id), 'mode': 'LOCAL_LAB', 'run_key': key},
        is_demo=False,
    )
    session.commit()
    return item, False


def _write_failure_report(workspace, *, key, error, backup_id=None, job_id=None, queue_id=None):
    payload = {
        'status': 'FAILED',
        'mode': 'LOCAL_LAB',
        'run_key': key,
        'error_code': error.code if isinstance(error, LabError) else 'local_lab_failed',
        'message': error.message if isinstance(error, LabError) else str(error)[:500],
        'failed_at': utc_text(datetime.now(UTC)),
        'backup_id': str(backup_id) if backup_id else None,
        'job_id': str(job_id) if job_id else None,
        'queue_item_id': str(queue_id) if queue_id else None,
        'encryption': 'NOT_ENCRYPTED',
    }
    reference = f'reports/failed-{backup_id or uuid.uuid4()}.json'
    try:
        workspace.write_json(workspace.root / reference, payload)
        return reference
    except Exception:  # noqa: BLE001 - failure evidence must not mask the original failure
        return None


def _record_failure(factory, workspace, *, key, token, job_id, queue_id, backup_id, error):
    if queue_id is not None and token is not None:
        with factory() as session:
            item = session.get(JobQueueItem, queue_id)
            job = session.get(BackupJob, job_id) if job_id else None
            if item is not None and item.status == QueueJobStatus.RUNNING:
                _queue(session).fail(item.id, token, 'local_lab_failed', str(error)[:500])
            if job is not None and job.status not in {
                JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.BLOCKED,
            }:
                transition_job(session, job, JobStatus.FAILED)
                job.result = 'local_lab_failed'
            audit.record(
                session,
                LAB_PRINCIPAL,
                'lab.backup.failed',
                'backup_job',
                job_id or queue_id or 'unknown',
                request_id=_request_id(key),
                outcome=audit.AuditOutcome.FAILURE,
                details={
                    'queue_item_id': str(queue_id) if queue_id else None,
                    'backup_id': str(backup_id) if backup_id else None,
                    'error_code': error.code if isinstance(error, LabError) else 'local_lab_failed',
                    'message': str(error)[:300],
                    'mode': 'LOCAL_LAB',
                },
                is_demo=False,
            )
            session.commit()
    return _write_failure_report(
        workspace,
        key=key,
        error=error,
        backup_id=backup_id,
        job_id=job_id,
        queue_id=queue_id,
    )


def run_local_lab_backup(workspace: LabWorkspace | None = None, *, key='phase81-demo-001', authorized=False):
    workspace = workspace or workspace_for_cli()
    key = workspace.safe_run_key(key)
    workspace.ensure_authorized(authorized)
    with workspace.exclusive_run():
        scan = workspace.scan_source()
        workspace.check_capacity(scan.total_bytes)
        return _run_locked(workspace, key, scan)


def _run_locked(workspace, key, scan):
    engine, factory = _open_workspace_database(workspace)
    token = None
    job_id = None
    queue_id = None
    backup_id = None
    try:
        with factory() as session:
            _, system, location = _bootstrap_records(session, workspace)
            session.commit()
            item, already_completed = _create_request(session, workspace, system, key)
            if already_completed:
                return _completed_summary(session, workspace, item)
            queue = _queue(session)
            claimed = queue.claim_next(utcnow(), concurrency=1)
            if claimed is None or claimed.id != item.id:
                raise LabError('lab_busy', 'No single laboratory slot was available')
            token = claimed.lease_token
            queue_id = claimed.id
            job = session.get(BackupJob, claimed.backup_job_id)
            if job is None:
                raise LabError('job_missing', 'The laboratory request has no backup job')
            job_id = job.id
            job.attempts = claimed.attempts
            transition_job(session, job, JobStatus.RUNNING)
            audit.record(
                session,
                LAB_PRINCIPAL,
                'lab.backup.started',
                'backup_job',
                job.id,
                request_id=_request_id(key),
                details={'queue_item_id': str(claimed.id), 'attempt': claimed.attempts, 'mode': 'LOCAL_LAB'},
                is_demo=False,
            )
            session.commit()

        backup_id = uuid.uuid4()
        created_at = datetime.now(UTC)
        staging_dir = workspace.staging / str(backup_id)
        extraction_dir = workspace.verification / str(backup_id)
        build = build_archive(workspace, scan, staging_dir)
        verification = verify_archive(
            workspace,
            build.archive_path,
            build.records,
            build.directories,
            extraction_dir=extraction_dir,
        )
        extraction_reference = f'verification/{backup_id}'
        write_manifest(
            workspace,
            staging_dir,
            build=build,
            verification=verification,
            backup_id=str(backup_id),
            job_id=str(job_id),
            system_id=str(system.id),
            run_key=key,
            created_at=created_at,
            extraction_reference=extraction_reference,
        )
        final_dir, final_reference = workspace.final_directory(created_at, str(backup_id))
        workspace.publish_directory(staging_dir, final_dir)
        published = verify_published(workspace, final_dir, backup_id)
        storage_reference = f'{final_reference}/files.tar.gz'
        report_path = workspace.reports / f'{backup_id}.json'
        report = {
            'status': 'VERIFIED_PENDING_DATABASE',
            'mode': 'LOCAL_LAB',
            'run_key': key,
            'backup_id': str(backup_id),
            'job_id': str(job_id),
            'system_id': str(system.id),
            'archive': {
                'reference': storage_reference,
                'size_bytes': published['archive']['size_bytes'],
                'sha256': published['archive']['sha256'],
            },
            'manifest': {
                'reference': f'{final_reference}/manifest.json',
                'encryption': published['encryption'],
                'verification': published['verification'],
            },
            'verification': published['verification'],
            'database_registered': False,
            'created_at': published['created_at'],
        }
        workspace.write_json(report_path, report)

        with factory() as session:
            item = session.get(JobQueueItem, queue_id)
            job = session.get(BackupJob, job_id)
            location = session.get(StorageLocation, location.id)
            if item is None or item.status != QueueJobStatus.RUNNING or item.lease_token != token:
                raise LabError('stale_lease', 'The laboratory lease is stale; the artifact was not registered')
            if job is None:
                raise LabError('job_missing', 'The laboratory job disappeared before registration')
            transition_job(session, job, JobStatus.TRANSFERRING)
            transition_job(session, job, JobStatus.VERIFYING)
            artifact = BackupArtifact(
                id=backup_id,
                system_id=system.id,
                hosting_account_id=system.hosting_account_id,
                storage_location_id=location.id,
                backup_type=JobType.FILES,
                agent_identity=LAB_AGENT,
                size_bytes=published['archive']['size_bytes'],
                sha256=published['archive']['sha256'],
                encryption_status=EncryptionStatus.NOT_ENCRYPTED,
                authenticity_status=AuthenticityStatus.VERIFIED,
                verification_status=VerificationStatus.VERIFIED,
                catalog_status=CatalogStatus.VERIFIED,
                recovery_status=RecoveryStatus.NOT_REQUESTED,
                storage_reference=storage_reference,
                manifest_version='8.1',
                key_id='local-lab-no-encryption',
                manifest_valid=True,
                physical_expected=True,
                last_verified_at=utcnow(),
                execution_mode=ExecutionMode.LOCAL_LAB,
                is_demo=False,
            )
            session.add(artifact)
            session.flush()
            job.backup_artifact_id = artifact.id
            job.result = 'local_lab_backup_completed'
            transition_job(session, job, JobStatus.COMPLETED)
            _queue(session).complete(item.id, token, f'local_lab_backup_completed:{artifact.id}')
            _refresh_storage(session, workspace, location)
            audit.record(
                session,
                LAB_PRINCIPAL,
                'lab.backup.published',
                'backup_artifact',
                artifact.id,
                request_id=_request_id(key),
                details={
                    'storage_reference': storage_reference,
                    'sha256': artifact.sha256,
                    'size_bytes': artifact.size_bytes,
                    'encryption': 'NOT_ENCRYPTED',
                },
                is_demo=False,
            )
            audit.record(
                session,
                LAB_PRINCIPAL,
                'lab.backup.verified',
                'backup_artifact',
                artifact.id,
                request_id=_request_id(key),
                details={
                    'files_compared': published['verification']['files_compared'],
                    'restore_test': published['verification']['restore_test'],
                    'extraction_reference': published['verification']['extraction_reference'],
                },
                is_demo=False,
            )
            audit.record(
                session,
                LAB_PRINCIPAL,
                'lab.backup.completed',
                'backup_job',
                job.id,
                request_id=_request_id(key),
                details={
                    'artifact_id': str(artifact.id),
                    'status': job.status.value,
                    'mode': job.execution_mode.value,
                    'queue_item_id': str(item.id),
                },
                is_demo=False,
            )
            session.commit()

        summary = _summary(
            workspace,
            status='COMPLETED',
            backup_id=backup_id,
            job_id=job_id,
            queue_id=queue_id,
            system_id=system.id,
            artifact=artifact,
            manifest=published,
            idempotent=False,
            report_reference=f'reports/{backup_id}.json',
        )
        report['status'] = 'COMPLETED'
        report['database_registered'] = True
        try:
            workspace.write_json(report_path, report)
        except (OSError, LabError) as error:
            summary['report_warning'] = str(error)
        return summary
    except Exception as error:
        reference = _record_failure(
            factory,
            workspace,
            key=key,
            token=token,
            job_id=job_id,
            queue_id=queue_id,
            backup_id=backup_id,
            error=error,
        )
        if reference is not None:
            raise LabError(
                error.code if isinstance(error, LabError) else 'local_lab_failed',
                error.message if isinstance(error, LabError) else str(error)[:500],
                {'failure_report': reference},
            ) from error
        raise
    finally:
        engine.dispose()


def verify_backup(workspace: LabWorkspace | None = None, *, backup_id=None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    if not workspace.database_path.is_file():
        raise LabError('laboratory_not_prepared', 'The isolated laboratory database has not been prepared')
    engine, factory = _open_workspace_database(workspace)
    try:
        with factory() as session:
            statement = select(BackupArtifact).where(BackupArtifact.execution_mode == ExecutionMode.LOCAL_LAB)
            if backup_id is not None:
                statement = statement.where(BackupArtifact.id == uuid.UUID(str(backup_id)))
            artifact = session.scalar(statement.order_by(BackupArtifact.created_at.desc()).limit(1))
            if artifact is None:
                raise LabError('backup_not_found', 'No LOCAL_LAB artifact was found')
            reference = workspace.safe_relative(artifact.storage_reference)
            archive_path = workspace.repository / Path(reference)
            final_dir = archive_path.parent
            manifest = verify_published(workspace, final_dir, artifact.id)
            if manifest['archive']['sha256'] != artifact.sha256:
                raise LabError('artifact_checksum_mismatch', 'The catalog SHA-256 does not match the published archive')
            if manifest['archive']['size_bytes'] != artifact.size_bytes:
                raise LabError('artifact_size_mismatch', 'The catalog size does not match the published archive')
            job = session.scalar(
                select(BackupJob).where(BackupJob.backup_artifact_id == artifact.id)
            )
            item = session.scalar(
                select(JobQueueItem).where(JobQueueItem.backup_job_id == job.id)
            ) if job is not None else None
            return _summary(
                workspace,
                status='VERIFIED',
                backup_id=artifact.id,
                job_id=job.id if job is not None else None,
                queue_id=item.id if item is not None else None,
                system_id=artifact.system_id,
                artifact=artifact,
                manifest=manifest,
                idempotent=False,
                report_reference=f'reports/{artifact.id}.json',
            )
    finally:
        engine.dispose()


def laboratory_status(workspace: LabWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    fixture = None
    try:
        scan = workspace.scan_source()
        fixture = {'files': len(scan.files), 'bytes': scan.total_bytes}
    except LabError as error:
        fixture = {'error': error.code}
    status = {
        'root': str(workspace.root),
        'hold_active': workspace.hold_active(),
        'database_exists': workspace.database_path.is_file(),
        'fixture': fixture,
        'limits': {
            'max_source_bytes': workspace.limits.max_source_bytes,
            'max_files': workspace.limits.max_files,
            'max_lab_bytes': workspace.limits.max_lab_bytes,
            'timeout_seconds': workspace.limits.timeout_seconds,
        },
        'usage_bytes': workspace.usage_bytes(),
    }
    if not workspace.database_path.is_file():
        status['artifacts'] = 0
        return status
    engine, factory = _open_workspace_database(workspace)
    try:
        with factory() as session:
            status['artifacts'] = session.scalar(
                select(func.count()).select_from(BackupArtifact).where(
                    BackupArtifact.execution_mode == ExecutionMode.LOCAL_LAB
                )
            ) or 0
            status['jobs'] = session.scalar(
                select(func.count()).select_from(BackupJob).where(
                    BackupJob.execution_mode == ExecutionMode.LOCAL_LAB
                )
            ) or 0
            last = session.scalar(
                select(BackupArtifact)
                .where(BackupArtifact.execution_mode == ExecutionMode.LOCAL_LAB)
                .order_by(BackupArtifact.created_at.desc())
                .limit(1)
            )
            if last is not None:
                status['last_backup'] = {
                    'id': str(last.id),
                    'created_at': utc_text(last.created_at.replace(tzinfo=UTC) if last.created_at.tzinfo is None else last.created_at),
                    'size_bytes': last.size_bytes,
                    'sha256': last.sha256,
                    'storage_reference': last.storage_reference,
                    'encryption_status': last.encryption_status.value,
                    'verification_status': last.verification_status.value,
                }
            last_job = session.scalar(
                select(BackupJob)
                .where(BackupJob.execution_mode == ExecutionMode.LOCAL_LAB)
                .order_by(BackupJob.created_at.desc())
                .limit(1)
            )
            if last_job is not None:
                status['last_job'] = {
                    'id': str(last_job.id),
                    'status': last_job.status.value,
                    'result': last_job.result,
                }
        return status
    finally:
        engine.dispose()
