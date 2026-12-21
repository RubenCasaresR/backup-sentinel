"""Focused Phase 8.3 orchestration, isolation and recovery tests."""
import json
import shutil
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select

from backend.app.core.errors import APIError
from backend.app.core.time import utcnow
from backend.app.lab.phase83 import (
    _session,
    create_schedule,
    inspect,
    process_one,
    reconcile,
    tick,
    verify,
)
from backend.app.lab.phase83_workspace import Phase83LabWorkspace
from backend.app.lab.workspace import REPO_ROOT, LabError
from backend.app.models.entities import (
    Alert,
    BackupJob,
    BackupSchedule,
    JobQueueItem,
    Notification,
    ScheduleOccurrence,
    System,
)
from backend.app.models.enums import (
    AlertStatus,
    AutomationTaskType,
    ExecutionMode,
    JobStatus,
    JobType,
    QueueJobStatus,
    ScheduleKind,
    ScheduleOccurrenceStatus,
)
from backend.app.schemas.automation import ScheduleCreate, ScheduleUpdate
from backend.app.security.auth import Principal
from backend.app.services.dispatcher import (
    AutomationWorker,
    DispatchError,
    JobDispatcher,
)
from backend.app.services.queue import JobQueueService
from backend.app.services.recovery import JobRecoveryService
from backend.app.services.scheduler import SchedulerService
from backend.app.services.simulation import transition_job

NOW = datetime(2026, 2, 10, 12, 0, tzinfo=UTC)


def _local_schedule(session, system_id, *, name='Phase 8.3 local', minute_offset=1):
    schedule = BackupSchedule(
        system_id=system_id,
        name=name,
        kind=ScheduleKind.INTERVAL,
        timezone='UTC',
        interval_minutes=60,
        task_type=AutomationTaskType.BACKUP_FILES,
        execution_mode=ExecutionMode.LOCAL_LAB,
        priority=50,
        enabled=True,
        max_attempts=3,
        retry_backoff_seconds=0,
        catch_up_grace_minutes=60,
        next_run_at=NOW - timedelta(minutes=minute_offset),
        is_demo=False,
    )
    session.add(schedule)
    session.commit()
    return schedule


def _local_job(session, system_id, *, status=JobStatus.QUEUED):
    job = BackupJob(
        system_id=system_id,
        job_type=JobType.FILES,
        status=JobStatus.QUEUED,
        priority=50,
        attempts=0,
        execution_mode=ExecutionMode.LOCAL_LAB,
        is_demo=False,
    )
    session.add(job)
    session.flush()
    if status is JobStatus.RUNNING:
        transition_job(session, job, JobStatus.RUNNING)
    session.commit()
    return job


def test_phase83_workspace_rejects_unsafe_roots(tmp_path):
    with pytest.raises(LabError) as outside:
        Phase83LabWorkspace.from_environment(str(tmp_path / 'phase83-outside'))
    assert outside.value.code == 'unsafe_lab_root'

    phase82 = REPO_ROOT / '.lab' / 'phase82-pytest'
    with pytest.raises(LabError) as wrong_phase:
        Phase83LabWorkspace.from_environment(str(phase82))
    assert wrong_phase.value.code == 'unsafe_lab_root'


def test_schedule_defaults_to_simulated_and_local_creation_requires_authorization(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    default = BackupSchedule(
        system_id=target.id,
        name='Phase 8.3 default mode',
        kind=ScheduleKind.INTERVAL,
        timezone='UTC',
        interval_minutes=5,
        task_type=AutomationTaskType.BACKUP_FILES,
        priority=50,
        enabled=True,
        max_attempts=3,
        retry_backoff_seconds=0,
        catch_up_grace_minutes=60,
        next_run_at=NOW,
        is_demo=False,
    )
    seeded_session.add(default)
    seeded_session.commit()
    seeded_session.refresh(default)
    assert default.execution_mode is ExecutionMode.SIMULATED

    payload = ScheduleCreate(
        system_id=target.id,
        name='Phase 8.3 authorization',
        kind=ScheduleKind.INTERVAL,
        timezone='UTC',
        interval_minutes=5,
        task_type=AutomationTaskType.BACKUP_FILES,
    )
    service = SchedulerService(seeded_session, settings)
    with pytest.raises(APIError) as denied:
        service.create(
            payload,
            Principal('test'),
            execution_mode=ExecutionMode.LOCAL_LAB,
        )
    assert denied.value.code == 'local_lab_authorization_required'

    with pytest.raises(APIError) as real:
        service.create(payload, Principal('test'), execution_mode=ExecutionMode.REAL)
    assert real.value.code == 'real_operations_disabled'

    unsupported = payload.model_copy(update={'task_type': AutomationTaskType.AGENT_CHECK})
    with pytest.raises(APIError) as task:
        service.create(
            unsupported,
            Principal('test'),
            execution_mode=ExecutionMode.LOCAL_LAB,
            local_lab_authorized=True,
        )
    assert task.value.code == 'local_lab_task_unsupported'

    created = service.create(
        payload,
        Principal('test'),
        execution_mode=ExecutionMode.LOCAL_LAB,
        local_lab_authorized=True,
        now=NOW,
    )
    assert created.execution_mode is ExecutionMode.LOCAL_LAB


def test_scheduler_creates_one_linked_local_job_and_advances(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    schedule = _local_schedule(seeded_session, target.id, minute_offset=0)
    result = SchedulerService(seeded_session, settings).run_due(NOW, local_lab_authorized=True)
    assert result['enqueued_local_lab'] == 1
    assert result['blocked_local_lab'] == 0

    occurrence = seeded_session.scalar(
        select(ScheduleOccurrence).where(ScheduleOccurrence.schedule_id == schedule.id)
    )
    item = seeded_session.scalar(
        select(JobQueueItem).where(JobQueueItem.occurrence_id == occurrence.id)
    )
    job = seeded_session.scalar(select(BackupJob).where(BackupJob.id == item.backup_job_id))
    assert occurrence.status is ScheduleOccurrenceStatus.QUEUED
    assert item.status is QueueJobStatus.QUEUED
    assert item.is_simulated is False
    assert item.real_operations_blocked is True
    assert item.payload['execution_mode'] == 'LOCAL_LAB'
    assert item.payload['secure_transfer'] is True
    assert job.execution_mode is ExecutionMode.LOCAL_LAB
    assert job.status is JobStatus.QUEUED
    assert item.system_id == job.system_id == target.id
    assert schedule.next_run_at == NOW + timedelta(minutes=60)

    second = SchedulerService(seeded_session, settings).run_due(NOW, local_lab_authorized=True)
    assert second['due_schedules'] == 0
    assert seeded_session.scalar(
        select(func.count()).select_from(JobQueueItem).where(JobQueueItem.occurrence_id == occurrence.id)
    ) == 1


def test_scheduler_blocks_local_without_authorization_and_real(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    unauthorized = _local_schedule(seeded_session, target.id, name='Phase 8.3 unauthorized')
    real = _local_schedule(seeded_session, target.id, name='Phase 8.3 real')
    real.execution_mode = ExecutionMode.REAL
    seeded_session.commit()

    result = SchedulerService(seeded_session, settings).run_due(NOW)
    assert result['blocked_local_lab'] == 1
    assert result['blocked_real'] == 1
    assert result['enqueued_local_lab'] == 0
    assert seeded_session.scalar(
        select(func.count()).select_from(JobQueueItem).join(
            ScheduleOccurrence, JobQueueItem.occurrence_id == ScheduleOccurrence.id
        ).where(ScheduleOccurrence.schedule_id.in_([unauthorized.id, real.id]))
    ) == 0


def test_dispatcher_rejects_real_and_unavailable_local(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    real = JobQueueItem(
        system_id=target.id,
        task_type=AutomationTaskType.BACKUP_FILES,
        status=QueueJobStatus.QUEUED,
        priority=50,
        idempotency_key='phase83-real',
        available_at=NOW,
        attempts=0,
        max_attempts=3,
        payload={'execution_mode': 'REAL'},
        is_simulated=False,
        real_operations_blocked=True,
        is_demo=False,
    )
    seeded_session.add(real)
    seeded_session.commit()
    with pytest.raises(DispatchError) as error:
        JobDispatcher(seeded_session, settings).dispatch(real)
    assert error.value.code == 'real_operations_disabled'

    job = _local_job(seeded_session, target.id)
    local = JobQueueItem(
        system_id=target.id,
        backup_job_id=job.id,
        task_type=AutomationTaskType.BACKUP_FILES,
        status=QueueJobStatus.QUEUED,
        priority=50,
        idempotency_key='phase83-local-no-executor',
        available_at=NOW,
        attempts=0,
        max_attempts=3,
        payload={'execution_mode': 'LOCAL_LAB', 'secure_transfer': True},
        is_simulated=False,
        real_operations_blocked=True,
        is_demo=False,
    )
    seeded_session.add(local)
    seeded_session.commit()
    with pytest.raises(DispatchError) as error:
        JobDispatcher(seeded_session, settings).dispatch(local)
    assert error.value.code == 'local_lab_unavailable'


def test_dispatcher_local_executor_receives_only_valid_item(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    job = _local_job(seeded_session, target.id)
    item = JobQueueItem(
        system_id=target.id,
        backup_job_id=job.id,
        task_type=AutomationTaskType.BACKUP_FILES,
        status=QueueJobStatus.QUEUED,
        priority=50,
        idempotency_key='phase83-local-executor',
        available_at=NOW,
        attempts=0,
        max_attempts=3,
        payload={'execution_mode': 'LOCAL_LAB', 'secure_transfer': True},
        is_simulated=False,
        real_operations_blocked=True,
        is_demo=False,
    )
    seeded_session.add(item)
    seeded_session.commit()
    received = []
    dispatcher = JobDispatcher(
        seeded_session,
        settings,
        local_lab_executor=lambda candidate: received.append(candidate.id) or 'local-ok',
    )
    assert dispatcher.dispatch(item) == 'local-ok'
    assert received == [item.id]

    item.real_operations_blocked = False
    seeded_session.commit()
    with pytest.raises(DispatchError) as error:
        dispatcher.dispatch(item)
    assert error.value.code == 'real_operations_not_blocked'


def test_local_schedule_rejects_unsupported_task_updates(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    payload = ScheduleCreate(
        system_id=target.id,
        name='Phase 8.3 update guard',
        kind=ScheduleKind.INTERVAL,
        timezone='UTC',
        interval_minutes=5,
        task_type=AutomationTaskType.BACKUP_FILES,
    )
    service = SchedulerService(seeded_session, settings)
    schedule = service.create(
        payload,
        Principal('test'),
        execution_mode=ExecutionMode.LOCAL_LAB,
        local_lab_authorized=True,
        now=NOW,
    )
    with pytest.raises(APIError) as error:
        service.update(
            schedule.id,
            ScheduleUpdate(task_type=AutomationTaskType.AGENT_CHECK),
            Principal('test'),
        )
    assert error.value.code == 'local_lab_task_unsupported'


def test_worker_routes_local_executor_and_completes_queue(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    job = _local_job(seeded_session, target.id)
    item = JobQueueItem(
        system_id=target.id,
        backup_job_id=job.id,
        task_type=AutomationTaskType.BACKUP_FILES,
        status=QueueJobStatus.QUEUED,
        priority=50,
        idempotency_key='phase83-worker-local',
        available_at=NOW,
        attempts=0,
        max_attempts=3,
        payload={'execution_mode': 'LOCAL_LAB', 'secure_transfer': True},
        is_simulated=False,
        real_operations_blocked=True,
        is_demo=False,
    )
    seeded_session.add(item)
    seeded_session.commit()
    seen = []
    worker = AutomationWorker(
        seeded_session,
        settings,
        local_lab_executor=lambda candidate: seen.append(candidate.id) or 'local-completed',
    )
    processed = worker.process_one(NOW)
    assert processed.id == item.id
    assert processed.status is QueueJobStatus.COMPLETED
    assert seen == [item.id]


def test_schedule_api_cannot_choose_local_lab(seeded_client):
    system_id = seeded_client.get('/api/v1/systems', params={'page_size': 1}).json()['items'][0]['id']
    base = {
        'system_id': system_id,
        'name': 'Phase 8.3 API mode',
        'kind': 'INTERVAL',
        'timezone': 'UTC',
        'interval_minutes': 5,
        'task_type': 'BACKUP_FILES',
    }
    rejected = seeded_client.post('/api/v1/schedules', json={**base, 'execution_mode': 'LOCAL_LAB'})
    assert rejected.status_code == 422
    created = seeded_client.post('/api/v1/schedules', json=base)
    assert created.status_code == 201, created.text
    assert created.json()['execution_mode'] == 'SIMULATED'


def test_local_recovery_requeues_job_and_rejects_stale_owner(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    job = _local_job(seeded_session, target.id)
    item = JobQueueItem(
        system_id=target.id,
        backup_job_id=job.id,
        task_type=AutomationTaskType.BACKUP_FILES,
        status=QueueJobStatus.QUEUED,
        priority=50,
        idempotency_key='phase83-recovery',
        available_at=NOW,
        attempts=0,
        max_attempts=3,
        payload={'execution_mode': 'LOCAL_LAB', 'secure_transfer': True},
        is_simulated=False,
        real_operations_blocked=True,
        is_demo=False,
    )
    seeded_session.add(item)
    seeded_session.commit()
    claimed = JobQueueService(seeded_session, settings).claim_next(NOW, lease_seconds=1)
    transition_job(seeded_session, job, JobStatus.RUNNING)
    seeded_session.commit()
    old_token = claimed.lease_token

    result = JobRecoveryService(seeded_session, settings).recover_expired(NOW + timedelta(seconds=2))
    assert result['recovered'] == 1
    assert item.status is QueueJobStatus.QUEUED
    assert item.recovery_count == 1
    assert job.status is JobStatus.QUEUED
    new_claim = JobQueueService(seeded_session, settings).claim_next(NOW + timedelta(seconds=2))
    assert new_claim.id == item.id
    with pytest.raises(APIError) as stale:
        JobQueueService(seeded_session, settings).complete(item.id, old_token, 'late', NOW + timedelta(seconds=3))
    assert stale.value.code == 'stale_lease'


def test_local_recovery_limit_fails_job_and_occurrence(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    schedule = _local_schedule(seeded_session, target.id, name='Phase 8.3 recovery limit')
    occurrence = ScheduleOccurrence(
        schedule_id=schedule.id,
        scheduled_for=NOW - timedelta(minutes=1),
        dedupe_key=f'{schedule.id}:{NOW.isoformat()}',
        status=ScheduleOccurrenceStatus.RUNNING,
        is_demo=False,
    )
    seeded_session.add(occurrence)
    job = _local_job(seeded_session, target.id, status=JobStatus.RUNNING)
    item = JobQueueItem(
        system_id=target.id,
        occurrence_id=occurrence.id,
        backup_job_id=job.id,
        task_type=AutomationTaskType.BACKUP_FILES,
        status=QueueJobStatus.RUNNING,
        priority=50,
        idempotency_key='phase83-recovery-limit',
        available_at=NOW,
        attempts=1,
        max_attempts=1,
        lease_token='stale-owner',
        lease_expires_at=NOW - timedelta(seconds=1),
        payload={'execution_mode': 'LOCAL_LAB', 'secure_transfer': True},
        is_simulated=False,
        real_operations_blocked=True,
        is_demo=False,
    )
    seeded_session.add(item)
    seeded_session.commit()
    result = JobRecoveryService(seeded_session, settings).recover_expired(NOW)
    assert result['exhausted'] == 1
    assert item.status is QueueJobStatus.DEAD_LETTER
    assert occurrence.status is ScheduleOccurrenceStatus.FAILED
    assert job.status is JobStatus.FAILED


@pytest.fixture()
def phase83_root():
    root = Path(tempfile.mkdtemp(prefix='phase83-pytest-', dir=REPO_ROOT / '.lab'))
    workspace = Phase83LabWorkspace.from_environment(str(root))
    try:
        yield workspace
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_phase83_physical_scheduler_to_secure_artifact(phase83_root):
    now = utcnow()
    schedule = create_schedule(phase83_root, name='phase83-pytest-files', due_now=True, now=now)
    assert schedule['execution_mode'] == 'LOCAL_LAB'
    assert schedule['task_type'] == 'BACKUP_FILES'

    hold = phase83_root.root / 'RESOURCE-HOLD'
    hold.write_text('test hold', encoding='utf-8')
    phase83_root.hold_path = hold
    with pytest.raises(LabError) as held:
        tick(phase83_root, now=now)
    assert held.value.code == 'hold_active'
    with pytest.raises(LabError):
        process_one(phase83_root, now=now)

    ticked = tick(phase83_root, now=now, authorized=True)
    assert ticked['enqueued_local_lab'] == 1
    processed = process_one(phase83_root, now=now, authorized=True)
    assert processed['status'] == 'COMPLETED'
    assert processed['queue']['backup_job_id'] == processed['job']['id']
    assert processed['artifact']['execution_mode'] == 'LOCAL_LAB'
    assert processed['artifact']['encryption_status'] == 'ENCRYPTED'
    assert processed['artifact']['verification_status'] == 'VERIFIED'
    assert processed['job']['status'] == 'COMPLETED'
    assert processed['occurrence']['status'] == 'COMPLETED'
    assert processed['summary']['transfer']['tls_version'] == 'TLSv1.3'
    assert processed['summary']['signature'] == 'VERIFIED'
    artifact_id = processed['artifact']['id']

    checked = verify(phase83_root, backup_id=uuid.UUID(artifact_id))
    assert checked['status'] == 'VERIFIED'
    assert checked['artifact']['sha256'] == processed['artifact']['sha256']
    assert checked['verification']['files_compared'] == 5

    checkpoint = json.loads(Path(processed['checkpoint']).read_text(encoding='utf-8'))
    assert checkpoint['status'] == 'COMPLETED'
    assert checkpoint['backup_id'] == artifact_id

    inspected = inspect(phase83_root, queue_id=processed['queue']['id'])
    assert inspected['queue']['status'] == 'COMPLETED'
    assert inspected['job']['backup_artifact_id'] == artifact_id

    reconciled = reconcile(phase83_root)
    assert reconciled['registered'] == 1
    assert reconciled['orphan_payloads'] == []
    assert reconciled['mutated'] is False

    ticked_again = tick(phase83_root, now=now, authorized=True)
    assert ticked_again['due_schedules'] == 0
    idle = process_one(phase83_root, now=now, authorized=True)
    assert idle['status'] == 'IDLE'


def test_phase83_transient_failure_retries_and_then_completes(phase83_root, monkeypatch):
    now = utcnow()
    create_schedule(phase83_root, name='phase83-transient-retry', due_now=True, now=now)
    tick(phase83_root, now=now, authorized=True)

    def fail(*args, **kwargs):
        raise APIError(503, 'transfer_failed', 'forced transient transfer failure')

    monkeypatch.setattr('backend.app.lab.phase83.run_secure_queue_item', fail)
    first = process_one(phase83_root, now=now, authorized=True)
    assert first['status'] == 'QUEUED'
    assert first['queue']['attempts'] == 1
    assert first['job']['status'] == 'QUEUED'
    checkpoint = json.loads(Path(first['checkpoint']).read_text(encoding='utf-8'))
    assert checkpoint['status'] == 'FAILED'

    monkeypatch.undo()
    second = process_one(phase83_root, now=now + timedelta(seconds=10), authorized=True)
    assert second['status'] == 'COMPLETED'
    assert second['queue']['attempts'] == 2
    assert second['job']['status'] == 'COMPLETED'
    assert second['artifact']['verification_status'] == 'VERIFIED'


def test_phase83_permanent_failure_creates_local_alert_and_notification(phase83_root, monkeypatch):
    now = utcnow()
    create_schedule(phase83_root, name='phase83-alert-failure', due_now=True, now=now)
    tick(phase83_root, now=now, authorized=True)

    def fail(*args, **kwargs):
        raise APIError(500, 'verification_failed', 'forced local verification failure')

    monkeypatch.setattr('backend.app.lab.phase83.run_secure_queue_item', fail)
    processed = process_one(phase83_root, now=now, authorized=True)
    assert processed['status'] == 'DEAD_LETTER'
    assert processed['job']['status'] == 'FAILED'
    assert processed['occurrence']['status'] == 'FAILED'

    with _session(phase83_root) as session:
        alerts = list(session.scalars(select(Alert)).all())
        notifications = list(session.scalars(select(Notification)).all())
        assert len(alerts) == 1
        assert alerts[0].category == 'automation_local_lab'
        assert alerts[0].status is AlertStatus.OPEN
        assert len(notifications) == 1
        assert notifications[0].alert_id == alerts[0].id
