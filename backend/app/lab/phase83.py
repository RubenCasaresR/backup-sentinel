"""Phase 8.3: scheduler, queue and secure engine orchestration in isolation."""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy import func, select

from backend.app.core.time import as_utc, utcnow
from backend.app.lab.phase83_workspace import Phase83LabWorkspace, workspace_for_cli
from backend.app.lab.secure import (
    _bootstrap_records,
    _open_workspace_database,
    _prepare_locked,
    laboratory_status,
    run_secure_queue_item,
    verify_secure_backup,
)
from backend.app.lab.workspace import LabError
from backend.app.models.entities import (
    Alert,
    BackupArtifact,
    BackupJob,
    BackupSchedule,
    JobQueueItem,
    ScheduleOccurrence,
)
from backend.app.models.enums import (
    AlertSeverity,
    AlertStatus,
    AutomationTaskType,
    ExecutionMode,
    JobStatus,
    QueueJobStatus,
    ScheduleKind,
    ScheduleOccurrenceStatus,
)
from backend.app.schemas.automation import ScheduleCreate
from backend.app.security.auth import Principal
from backend.app.services.dispatcher import AutomationWorker
from backend.app.services.notifications import NotificationService
from backend.app.services.recovery import JobRecoveryService
from backend.app.services.scheduler import SchedulerService
from backend.app.services.simulation import transition_job

PHASE83_PRINCIPAL = Principal('phase83-cli')


class Phase83Settings:
    automation_worker_concurrency = 1
    automation_lease_seconds = 300
    automation_max_attempts = 3
    automation_retry_cap_seconds = 3600
    automation_max_recoveries = 3


SETTINGS = Phase83Settings()


@contextmanager
def _session(workspace):
    engine, factory = _open_workspace_database(workspace)
    try:
        with factory() as session:
            yield session
    finally:
        engine.dispose()


def _iso(value):
    if value is None:
        return None
    return as_utc(value).isoformat()


def _checkpoint(workspace, queue_id, status, **details):
    payload = {
        'phase': '8.3',
        'queue_id': str(queue_id),
        'status': status,
        'updated_at': utcnow().isoformat(),
        **details,
    }
    workspace.write_json(workspace.state / 'checkpoints' / f'{queue_id}.json', payload)
    return payload


def _checkpoint_status(workspace, queue_id):
    path = workspace.state / 'checkpoints' / f'{queue_id}.json'
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return value.get('status') if isinstance(value, dict) else None


def _alert_failure(session, item, job):
    if item.status not in {QueueJobStatus.FAILED, QueueJobStatus.DEAD_LETTER}:
        return None
    title = f'LOCAL_LAB backup failed: {item.idempotency_key}'[:200]
    existing = session.scalar(
        select(Alert).where(
            Alert.category == 'automation_local_lab',
            Alert.title == title,
            Alert.status != AlertStatus.RESOLVED,
        )
    )
    if existing is not None:
        return existing
    severity = AlertSeverity.HIGH if item.status is QueueJobStatus.DEAD_LETTER else AlertSeverity.MEDIUM
    alert = Alert(
        system_id=item.system_id,
        severity=severity,
        status=AlertStatus.OPEN,
        category='automation_local_lab',
        title=title,
        message=(
            f'Phase 8.3 LOCAL_LAB job {job.id if job else "missing"} failed after '
            f'{item.attempts}/{item.max_attempts} attempt(s): '
            f'{item.last_error_code or "unknown"} - {item.last_error or "no detail"}'
        )[:2000],
        is_demo=False,
    )
    session.add(alert)
    session.flush()
    NotificationService(session).for_alert(alert)
    return alert


def _ensure_records(workspace):
    with _session(workspace) as session:
        _, system, location = _bootstrap_records(session, workspace)
        session.commit()
        return system.id, location.id


def prepare_automation(workspace: Phase83LabWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    prepared = _prepare_locked(workspace)
    return {
        'status': 'PREPARED',
        'phase': '8.3',
        'root': str(workspace.root),
        'database': str(workspace.database_path),
        'system_id': str(prepared['system_id']),
        'storage_location_id': str(prepared['location_id']),
        'fixture_files': len(prepared['scan'].files),
        'fixture_bytes': prepared['scan'].total_bytes,
        'hold_active': workspace.hold_active(),
        'execution_mode': ExecutionMode.LOCAL_LAB.value,
        'limits': {
            'max_source_bytes': workspace.limits.max_source_bytes,
            'max_files': workspace.limits.max_files,
            'max_lab_bytes': workspace.limits.max_lab_bytes,
            'timeout_seconds': workspace.limits.timeout_seconds,
        },
    }


def _schedule_summary(schedule):
    return {
        'id': str(schedule.id),
        'name': schedule.name,
        'system_id': str(schedule.system_id),
        'execution_mode': schedule.execution_mode.value,
        'task_type': schedule.task_type.value,
        'kind': schedule.kind.value,
        'interval_minutes': schedule.interval_minutes,
        'enabled': schedule.enabled,
        'next_run_at': _iso(schedule.next_run_at),
        'last_run_at': _iso(schedule.last_run_at),
        'max_attempts': schedule.max_attempts,
        'retry_backoff_seconds': schedule.retry_backoff_seconds,
        'catch_up_grace_minutes': schedule.catch_up_grace_minutes,
    }


def create_schedule(
    workspace: Phase83LabWorkspace | None = None,
    *,
    name='phase83-files',
    interval_minutes=1,
    due_now=False,
    now=None,
):
    workspace = workspace or workspace_for_cli()
    now = as_utc(now) or utcnow()
    workspace.ensure_layout()
    system_id, _ = _ensure_records(workspace)
    with _session(workspace) as session:
        existing = session.scalar(
            select(BackupSchedule).where(
                BackupSchedule.system_id == system_id,
                BackupSchedule.name == name,
            )
        )
        if existing is not None:
            if existing.execution_mode is not ExecutionMode.LOCAL_LAB:
                raise LabError('schedule_conflict', 'An existing schedule with that name is not LOCAL_LAB')
            if due_now:
                existing.next_run_at = now
                session.commit()
            return _schedule_summary(existing)
        payload = ScheduleCreate(
            system_id=system_id,
            name=name,
            kind=ScheduleKind.INTERVAL,
            timezone='UTC',
            interval_minutes=interval_minutes,
            task_type=AutomationTaskType.BACKUP_FILES,
            priority=50,
            enabled=True,
            max_attempts=3,
            retry_backoff_seconds=5,
            catch_up_grace_minutes=60,
        )
        schedule = SchedulerService(session, SETTINGS).create(
            payload,
            PHASE83_PRINCIPAL,
            request_id='phase83-cli',
            execution_mode=ExecutionMode.LOCAL_LAB,
            local_lab_authorized=True,
            now=now,
        )
        if due_now:
            schedule.next_run_at = now
            session.commit()
        return _schedule_summary(schedule)


def make_schedule_due(workspace: Phase83LabWorkspace | None = None, *, name='phase83-files', now=None):
    workspace = workspace or workspace_for_cli()
    now = as_utc(now) or utcnow()
    with _session(workspace) as session:
        schedule = session.scalar(select(BackupSchedule).where(BackupSchedule.name == name))
        if schedule is None:
            raise LabError('schedule_missing', 'No Phase 8.3 schedule exists')
        if schedule.execution_mode is not ExecutionMode.LOCAL_LAB:
            raise LabError('schedule_conflict', 'The selected schedule is not LOCAL_LAB')
        schedule.next_run_at = now
        session.commit()
        return _schedule_summary(schedule)


def tick(workspace: Phase83LabWorkspace | None = None, *, now=None, authorized=False, max_schedules=20):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_authorized(authorized)
    now = as_utc(now) or utcnow()
    with _session(workspace) as session:
        result = SchedulerService(session, SETTINGS).run_due(
            now=now,
            max_schedules=max_schedules,
            local_lab_authorized=True,
        )
    result['generated_at'] = _iso(result.get('generated_at'))
    result['phase'] = '8.3'
    result['execution_mode'] = ExecutionMode.LOCAL_LAB.value
    result['hold_active'] = workspace.hold_active()
    return result


def _queue_summary(item):
    if item is None:
        return None
    return {
        'id': str(item.id),
        'system_id': str(item.system_id) if item.system_id else None,
        'backup_job_id': str(item.backup_job_id) if item.backup_job_id else None,
        'occurrence_id': str(item.occurrence_id) if item.occurrence_id else None,
        'task_type': item.task_type.value,
        'status': item.status.value,
        'attempts': item.attempts,
        'max_attempts': item.max_attempts,
        'recovery_count': item.recovery_count,
        'last_error_code': item.last_error_code,
        'last_error': item.last_error,
        'result': item.result,
        'is_simulated': item.is_simulated,
        'real_operations_blocked': item.real_operations_blocked,
        'available_at': _iso(item.available_at),
        'started_at': _iso(item.started_at),
        'finished_at': _iso(item.finished_at),
    }


def _job_summary(job):
    if job is None:
        return None
    return {
        'id': str(job.id),
        'system_id': str(job.system_id),
        'status': job.status.value,
        'execution_mode': job.execution_mode.value,
        'attempts': job.attempts,
        'backup_artifact_id': str(job.backup_artifact_id) if job.backup_artifact_id else None,
        'result': job.result,
        'started_at': _iso(job.started_at),
        'finished_at': _iso(job.finished_at),
    }


def _artifact_summary(artifact):
    if artifact is None:
        return None
    return {
        'id': str(artifact.id),
        'system_id': str(artifact.system_id),
        'size_bytes': artifact.size_bytes,
        'sha256': artifact.sha256,
        'encryption_status': artifact.encryption_status.value,
        'authenticity_status': artifact.authenticity_status.value,
        'verification_status': artifact.verification_status.value,
        'catalog_status': artifact.catalog_status.value,
        'execution_mode': artifact.execution_mode.value,
        'storage_reference': artifact.storage_reference,
        'last_verified_at': _iso(artifact.last_verified_at),
        'created_at': _iso(artifact.created_at),
    }


def _occurrence_summary(occurrence):
    if occurrence is None:
        return None
    return {
        'id': str(occurrence.id),
        'schedule_id': str(occurrence.schedule_id),
        'scheduled_for': _iso(occurrence.scheduled_for),
        'status': occurrence.status.value,
        'attempt_count': occurrence.attempt_count,
        'recovered': occurrence.recovered,
        'failure_code': occurrence.failure_code,
        'result': occurrence.result,
        'finished_at': _iso(occurrence.finished_at),
    }


def _finalize_orphan_job(session, item):
    if item is None or item.backup_job_id is None:
        return
    if item.status not in {QueueJobStatus.FAILED, QueueJobStatus.DEAD_LETTER}:
        return
    job = session.get(BackupJob, item.backup_job_id)
    if job is None or job.execution_mode is not ExecutionMode.LOCAL_LAB:
        return
    if job.status in {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}:
        return
    if job.status is not JobStatus.BLOCKED:
        transition_job(session, job, JobStatus.BLOCKED)
    transition_job(session, job, JobStatus.FAILED)
    job.result = item.last_error_code or 'local_lab_failed'
    session.flush()


def process_one(workspace: Phase83LabWorkspace | None = None, *, now=None, authorized=False):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_authorized(authorized)
    now = as_utc(now) or utcnow()
    captured = {}

    def execute(item):
        _checkpoint(workspace, item.id, 'RUNNING', job_id=str(item.backup_job_id), attempt=item.attempts)
        try:
            summary = run_secure_queue_item(
                workspace,
                queue_id=item.id,
                token=item.lease_token,
                job_id=item.backup_job_id,
                key=str(item.id),
                authorized=True,
            )
        except Exception as error:
            _checkpoint(
                workspace,
                item.id,
                'FAILED',
                job_id=str(item.backup_job_id),
                last_stage=_checkpoint_status(workspace, item.id),
                error_code=getattr(error, 'code', 'secure_lab_failed'),
                error=str(error)[:300],
            )
            raise
        captured['summary'] = summary
        _checkpoint(
            workspace,
            item.id,
            'COMPLETED',
            job_id=str(item.backup_job_id),
            backup_id=str(summary.get('backup_id')),
        )
        return f"secure_local_lab_transfer_completed:{summary.get('backup_id')}"

    with _session(workspace) as session:
        item = AutomationWorker(session, SETTINGS, local_lab_executor=execute).process_one(now=now)
        if item is None:
            return {
                'status': 'IDLE',
                'phase': '8.3',
                'execution_mode': ExecutionMode.LOCAL_LAB.value,
                'message': 'No queued Phase 8.3 work is available',
            }
        _finalize_orphan_job(session, item)
        queue_id = item.id
        session.commit()

    with _session(workspace) as session:
        item = session.get(JobQueueItem, queue_id)
        job = session.get(BackupJob, item.backup_job_id) if item and item.backup_job_id else None
        occurrence = session.get(ScheduleOccurrence, item.occurrence_id) if item and item.occurrence_id else None
        artifact = session.get(BackupArtifact, job.backup_artifact_id) if job and job.backup_artifact_id else None
        if item is not None:
            _alert_failure(session, item, job)
            session.commit()
        return {
            'status': item.status.value if item else 'MISSING',
            'phase': '8.3',
            'execution_mode': ExecutionMode.LOCAL_LAB.value,
            'queue': _queue_summary(item),
            'job': _job_summary(job),
            'occurrence': _occurrence_summary(occurrence),
            'artifact': _artifact_summary(artifact),
            'summary': captured.get('summary'),
            'checkpoint': str(workspace.state / 'checkpoints' / f'{queue_id}.json'),
        }


def inspect(workspace: Phase83LabWorkspace | None = None, *, queue_id=None):
    workspace = workspace or workspace_for_cli()
    if not workspace.database_path.is_file():
        raise LabError('laboratory_not_prepared', 'The Phase 8.3 laboratory database does not exist')
    with _session(workspace) as session:
        item = session.get(JobQueueItem, uuid.UUID(str(queue_id))) if queue_id else session.scalar(
            select(JobQueueItem).order_by(JobQueueItem.created_at.desc()).limit(1)
        )
        job = session.get(BackupJob, item.backup_job_id) if item and item.backup_job_id else None
        occurrence = session.get(ScheduleOccurrence, item.occurrence_id) if item and item.occurrence_id else None
        artifact = session.get(BackupArtifact, job.backup_artifact_id) if job and job.backup_artifact_id else None
        counts = {
            status.value: session.scalar(
                select(func.count()).select_from(JobQueueItem).where(JobQueueItem.status == status)
            ) or 0
            for status in QueueJobStatus
        }
        return {
            'phase': '8.3',
            'execution_mode': ExecutionMode.LOCAL_LAB.value,
            'queue_counts': counts,
            'queue': _queue_summary(item),
            'job': _job_summary(job),
            'occurrence': _occurrence_summary(occurrence),
            'artifact': _artifact_summary(artifact),
        }


def status(workspace: Phase83LabWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    result = laboratory_status(workspace)
    result['phase'] = '8.3'
    if workspace.database_path.is_file():
        with _session(workspace) as session:
            result['schedules'] = session.scalar(select(func.count()).select_from(BackupSchedule)) or 0
            result['queue'] = {
                status.value: session.scalar(
                    select(func.count()).select_from(JobQueueItem).where(JobQueueItem.status == status)
                ) or 0
                for status in QueueJobStatus
            }
            result['occurrences'] = {
                status.value: session.scalar(
                    select(func.count()).select_from(ScheduleOccurrence).where(ScheduleOccurrence.status == status)
                ) or 0
                for status in ScheduleOccurrenceStatus
            }
    return result


def recover(workspace: Phase83LabWorkspace | None = None, *, now=None, authorized=False):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_authorized(authorized)
    now = as_utc(now) or utcnow()
    with _session(workspace) as session:
        result = JobRecoveryService(session, SETTINGS).recover_expired(now=now, max_jobs=10)
        for item in session.scalars(
            select(JobQueueItem).where(JobQueueItem.status == QueueJobStatus.DEAD_LETTER)
        ).all():
            job = session.get(BackupJob, item.backup_job_id) if item.backup_job_id else None
            _alert_failure(session, item, job)
        session.commit()
    result['phase'] = '8.3'
    result['execution_mode'] = ExecutionMode.LOCAL_LAB.value
    return result


def reconcile(workspace: Phase83LabWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    if not workspace.database_path.is_file():
        raise LabError('laboratory_not_prepared', 'The Phase 8.3 laboratory database does not exist')
    with _session(workspace) as session:
        artifacts = list(
            session.scalars(
                select(BackupArtifact).where(BackupArtifact.execution_mode == ExecutionMode.LOCAL_LAB)
            ).all()
        )
        references = {artifact.storage_reference for artifact in artifacts}
        on_disk = {
            str(path.relative_to(workspace.repository))
            for path in (workspace.repository.glob('*/payload.age'))
        }
        reports = {}
        for path in sorted(workspace.reports.glob('*.json')):
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            reports[path.name] = data.get('status')
        return {
            'phase': '8.3',
            'registered': len(artifacts),
            'registered_references': sorted(references),
            'orphan_payloads': sorted(on_disk - references),
            'pending_database_reports': sorted(
                name for name, value in reports.items() if value == 'VERIFIED_PENDING_DATABASE'
            ),
            'mutated': False,
        }


def verify(workspace: Phase83LabWorkspace | None = None, *, backup_id=None):
    workspace = workspace or workspace_for_cli()
    return verify_secure_backup(workspace, backup_id=backup_id)


def _parse_at(value):
    if value is None:
        return utcnow()
    normalized = value.replace('Z', '+00:00')
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _parser():
    parser = argparse.ArgumentParser(prog='backup-sentinel-phase83')
    parser.add_argument('--root', help='Optional phase83 directory under the repository .lab directory')
    subparsers = parser.add_subparsers(dest='command', required=True)
    subparsers.add_parser('prepare', help='Prepare the isolated Phase 8.3 fixture and SQLite catalog')
    schedule = subparsers.add_parser('schedule', help='Create or reuse one LOCAL_LAB files schedule')
    schedule.add_argument('--name', default='phase83-files')
    schedule.add_argument('--interval-minutes', type=int, default=1)
    schedule.add_argument('--due-now', action='store_true', help='Make the schedule due immediately')
    schedule.add_argument('--at', help='UTC instant for schedule creation')
    tick_parser = subparsers.add_parser('tick', help='Evaluate due schedules once')
    tick_parser.add_argument('--at', help='UTC instant for the scheduled tick')
    tick_parser.add_argument('--max-schedules', type=int, default=20)
    tick_parser.add_argument('--authorized', action='store_true', help='Explicit authorization for one local operation')
    process = subparsers.add_parser('process', help='Process one queued LOCAL_LAB item')
    process.add_argument('--at', help='UTC instant for queue selection')
    process.add_argument('--authorized', action='store_true', help='Explicit authorization for one local operation')
    run = subparsers.add_parser('run', help='Create a due schedule, tick once and process one item')
    run.add_argument('--authorized', action='store_true', help='Explicit authorization for one local operation')
    run.add_argument('--name', default='phase83-files')
    run.add_argument('--at', help='UTC instant for the one-shot run')
    subparsers.add_parser('status', help='Read-only Phase 8.3 status')
    inspect_parser = subparsers.add_parser('inspect', help='Read one queue item and its job/artifact')
    inspect_parser.add_argument('--queue-id')
    verify_parser = subparsers.add_parser('verify', help='Re-verify a published Phase 8.3 artifact')
    verify_parser.add_argument('--backup-id')
    recover_parser = subparsers.add_parser('recover', help='Recover expired LOCAL_LAB leases')
    recover_parser.add_argument('--at')
    recover_parser.add_argument('--authorized', action='store_true')
    subparsers.add_parser('reconcile', help='Read-only artifact/report reconciliation')
    return parser


def main(argv=None):
    os.umask(0o077)
    args = _parser().parse_args(argv)
    try:
        workspace = workspace_for_cli(args.root)
        if args.command == 'prepare':
            result = prepare_automation(workspace)
        elif args.command == 'schedule':
            result = create_schedule(
                workspace,
                name=args.name,
                interval_minutes=args.interval_minutes,
                due_now=args.due_now,
                now=_parse_at(args.at),
            )
        elif args.command == 'tick':
            result = tick(workspace, now=_parse_at(args.at), authorized=args.authorized, max_schedules=args.max_schedules)
        elif args.command == 'process':
            result = process_one(workspace, now=_parse_at(args.at), authorized=args.authorized)
        elif args.command == 'run':
            now = _parse_at(args.at)
            workspace.ensure_authorized(args.authorized)
            create_schedule(workspace, name=args.name, due_now=True, now=now)
            result = tick(workspace, now=now, authorized=True)
            processed = process_one(workspace, now=now, authorized=True)
            result = {'tick': result, 'process': processed}
        elif args.command == 'inspect':
            result = inspect(workspace, queue_id=args.queue_id)
        elif args.command == 'verify':
            result = verify(workspace, backup_id=uuid.UUID(args.backup_id) if args.backup_id else None)
        elif args.command == 'recover':
            result = recover(workspace, now=_parse_at(args.at), authorized=args.authorized)
        elif args.command == 'reconcile':
            result = reconcile(workspace)
        else:
            result = status(workspace)
        _print(result)
        process_result = result.get('process') if isinstance(result, dict) else None
        failed = (
            isinstance(result, dict)
            and result.get('status') in {'FAILED', 'DEAD_LETTER'}
        ) or (
            isinstance(process_result, dict)
            and process_result.get('status') in {'FAILED', 'DEAD_LETTER'}
        )
        return 1 if failed else 0
    except LabError as error:
        _print(
            {
                'status': 'ERROR',
                'phase': '8.3',
                'code': error.code,
                'message': error.message,
                'details': error.details,
            },
            stream=sys.stderr,
        )
        return 2 if error.code in {'hold_active', 'lab_busy'} else 1
    except (ValueError, OSError) as error:
        _print({'status': 'ERROR', 'phase': '8.3', 'code': 'invalid_argument', 'message': str(error)}, stream=sys.stderr)
        return 1


def _print(value, stream=sys.stdout):
    json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
    stream.write('\n')


if __name__ == '__main__':
    raise SystemExit(main())
