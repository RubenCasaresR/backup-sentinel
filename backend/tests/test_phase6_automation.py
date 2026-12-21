"""Phase 6 schedule, queue, retry, worker and manual tick tests."""
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.app.core.errors import APIError
from backend.app.core.schedule_math import next_run, preview
from backend.app.core.time import utcnow
from backend.app.models.entities import (
    BackupJob,
    BackupSchedule,
    JobQueueItem,
    ScheduleOccurrence,
    System,
)
from backend.app.models.enums import (
    AutomationTaskType,
    QueueJobStatus,
    ScheduleKind,
    ScheduleOccurrenceStatus,
)
from backend.app.schemas.automation import SchedulePreviewRequest
from backend.app.services.automation import AutomationService
from backend.app.services.demo import seed_demo
from backend.app.services.queue import JobQueueService
from backend.app.services.recovery import JobRecoveryService
from backend.app.services.retry import RetryPolicyService
from backend.app.services.scheduler import SchedulerService
from backend.tests.auth_helpers import authenticate_client

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def _schedule(session, system_id, **overrides):
    values = {
        'system_id': system_id,
        'name': f'Schedule {overrides.get("name_suffix", "one")}',
        'kind': ScheduleKind.INTERVAL,
        'timezone': 'UTC',
        'interval_minutes': 120,
        'task_type': AutomationTaskType.AGENT_CHECK,
        'priority': 50,
        'enabled': True,
        'max_attempts': 3,
        'retry_backoff_seconds': 0,
        'catch_up_grace_minutes': 60,
        'next_run_at': NOW - timedelta(minutes=5),
        'is_demo': False,
    }
    values.update({key: value for key, value in overrides.items() if key != 'name_suffix'})
    schedule = BackupSchedule(**values)
    session.add(schedule)
    session.commit()
    return schedule


def test_schedule_math_daily_weekly_monthly_and_interval():
    assert next_run(ScheduleKind.DAILY, 'UTC', '02:30', None, None, None, NOW) == datetime(
        2026, 1, 16, 2, 30, tzinfo=UTC,
    )
    assert next_run(ScheduleKind.WEEKLY, 'UTC', '03:00', 0, None, None, NOW) == datetime(
        2026, 1, 19, 3, 0, tzinfo=UTC,
    )
    january_end = datetime(2026, 1, 31, 23, 0, tzinfo=UTC)
    assert next_run(ScheduleKind.MONTHLY, 'UTC', '01:00', None, 31, None, january_end) == datetime(
        2026, 2, 28, 1, 0, tzinfo=UTC,
    )
    assert next_run(ScheduleKind.INTERVAL, 'UTC', None, None, None, 15, NOW) == NOW + timedelta(minutes=15)


def test_schedule_math_dst_nonexistent_and_ambiguous_times():
    nonexistent = datetime(2026, 3, 8, 0, 0, tzinfo=UTC)
    shifted = next_run(ScheduleKind.DAILY, 'America/New_York', '02:30', None, None, None, nonexistent)
    assert shifted == datetime(2026, 3, 8, 7, 0, tzinfo=UTC)
    ambiguous_after = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)
    first = next_run(ScheduleKind.DAILY, 'America/New_York', '01:30', None, None, None, ambiguous_after)
    assert first == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)


def test_schedule_preview_stops_for_manual():
    manual = SchedulePreviewRequest(kind=ScheduleKind.MANUAL)
    assert preview(manual, NOW, 5) == []
    interval = SchedulePreviewRequest(kind=ScheduleKind.INTERVAL, interval_minutes=10, count=3)
    assert preview(interval, NOW, 3) == [NOW + timedelta(minutes=10), NOW + timedelta(minutes=20), NOW + timedelta(minutes=30)]


def test_retry_policy_backoff_permanent_and_exhaustion():
    policy = RetryPolicyService(base_seconds=10, cap_seconds=25, max_attempts=3)
    assert policy.delay_for(1) == 10
    assert policy.delay_for(2) == 20
    assert policy.delay_for(3) == 25
    assert policy.decide(1, 'transient').retry is True
    assert policy.decide(3, 'transient').retry is False
    permanent = policy.decide(1, 'signature_invalid')
    assert permanent.permanent is True
    assert permanent.retry is False


def test_queue_idempotency_and_priority(db_session, settings):
    queue = JobQueueService(db_session, settings)
    low = queue.enqueue(AutomationTaskType.AGENT_CHECK, 'job-low', priority=10, available_at=NOW)
    high = queue.enqueue(AutomationTaskType.AGENT_CHECK, 'job-high', priority=90, available_at=NOW)
    duplicate = queue.enqueue(AutomationTaskType.AGENT_CHECK, 'job-low', priority=99, available_at=NOW)
    db_session.commit()
    assert duplicate.id == low.id
    claimed = queue.claim_next(NOW)
    assert claimed.id == high.id


def test_queue_single_slot_concurrency(db_session, settings):
    queue = JobQueueService(db_session, settings)
    queue.enqueue(AutomationTaskType.AGENT_CHECK, 'slot-one', available_at=NOW)
    queue.enqueue(AutomationTaskType.AGENT_CHECK, 'slot-two', available_at=NOW)
    db_session.commit()
    first = queue.claim_next(NOW)
    assert first is not None
    assert queue.claim_next(NOW) is None


def test_queue_retry_exhaustion_and_permanent_failure(db_session, settings):
    queue = JobQueueService(db_session, settings)
    transient = queue.enqueue(
        AutomationTaskType.AGENT_CHECK, 'retry-job', max_attempts=2, retry_base_seconds=10,
        available_at=NOW,
    )
    db_session.commit()
    claimed = queue.claim_next(NOW)
    queue.fail(claimed.id, claimed.lease_token, 'temporary_error', 'temporary', NOW)
    db_session.commit()
    assert transient.status is QueueJobStatus.QUEUED
    assert transient.available_at == NOW + timedelta(seconds=10)
    second = queue.claim_next(NOW + timedelta(seconds=10))
    queue.fail(second.id, second.lease_token, 'temporary_error', 'temporary', NOW + timedelta(seconds=10))
    db_session.commit()
    assert transient.status is QueueJobStatus.FAILED

    permanent = queue.enqueue(AutomationTaskType.AGENT_CHECK, 'permanent-job', available_at=NOW + timedelta(seconds=20))
    db_session.commit()
    claimed = queue.claim_next(NOW + timedelta(seconds=20))
    queue.fail(claimed.id, claimed.lease_token, 'signature_invalid', 'invalid signature', NOW + timedelta(seconds=20))
    db_session.commit()
    assert permanent.status is QueueJobStatus.DEAD_LETTER


def test_queue_rejects_stale_lease(db_session, settings):
    queue = JobQueueService(db_session, settings)
    queue.enqueue(AutomationTaskType.AGENT_CHECK, 'lease-job', available_at=NOW)
    db_session.commit()
    claimed = queue.claim_next(NOW)
    with pytest.raises(APIError) as error:
        queue.complete(claimed.id, 'wrong-token', 'result', NOW)
    assert error.value.code == 'stale_lease'


def test_recovery_requeues_expired_lease_and_rejects_old_token(db_session, settings):
    queue = JobQueueService(db_session, settings)
    queue.enqueue(AutomationTaskType.AGENT_CHECK, 'recovery-job', available_at=NOW)
    db_session.commit()
    old = queue.claim_next(NOW, lease_seconds=10)
    old_token = old.lease_token
    db_session.commit()
    result = JobRecoveryService(db_session, settings).recover_expired(NOW + timedelta(seconds=11))
    assert result == {'recovered': 1, 'exhausted': 0, 'checked': 1}
    assert old.status is QueueJobStatus.QUEUED
    assert old.recovery_count == 1
    new = queue.claim_next(NOW + timedelta(seconds=12))
    with pytest.raises(APIError) as error:
        queue.complete(old.id, old_token, 'late', NOW + timedelta(seconds=13))
    assert error.value.code == 'stale_lease'
    assert new.lease_token != old_token


def test_manual_tick_recovers_expired_lease(db_session, settings):
    queue = JobQueueService(db_session, settings)
    item = queue.enqueue(AutomationTaskType.AGENT_CHECK, 'tick-recovery', available_at=NOW)
    db_session.commit()
    queue.claim_next(NOW, lease_seconds=1)
    db_session.commit()
    response = AutomationService(db_session, settings).run_once(NOW + timedelta(seconds=2))
    db_session.expire_all()
    assert response.recovered == 1
    assert response.processed == 1
    assert item.recovery_count == 1
    assert item.status is QueueJobStatus.COMPLETED


def test_recovery_limit_marks_dead_letter(db_session, settings):
    queue = JobQueueService(db_session, settings)
    item = queue.enqueue(AutomationTaskType.AGENT_CHECK, 'exhausted-recovery', max_attempts=5, available_at=NOW)
    db_session.commit()
    claimed = queue.claim_next(NOW, lease_seconds=1)
    claimed.recovery_count = settings.automation_max_recoveries
    db_session.commit()
    JobRecoveryService(db_session, settings).recover_expired(NOW + timedelta(seconds=2))
    db_session.commit()
    assert item.status is QueueJobStatus.DEAD_LETTER
    assert item.last_error_code == 'recovery_limit_exceeded'


def test_scheduler_enqueues_due_once_and_advances(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    schedule = _schedule(seeded_session, target.id, name_suffix='due-once')
    result = SchedulerService(seeded_session, settings).run_due(NOW)
    assert result['due_schedules'] == 1
    assert result['enqueued'] == 1
    occurrence = seeded_session.scalar(select(ScheduleOccurrence).where(ScheduleOccurrence.schedule_id == schedule.id))
    item = seeded_session.scalar(select(JobQueueItem).where(JobQueueItem.occurrence_id == occurrence.id))
    assert occurrence.status is ScheduleOccurrenceStatus.QUEUED
    assert item.status is QueueJobStatus.QUEUED
    assert schedule.next_run_at == NOW - timedelta(minutes=5) + timedelta(minutes=120)
    second = SchedulerService(seeded_session, settings).run_due(NOW)
    assert second['due_schedules'] == 0


def test_scheduler_marks_occurrence_missed_outside_grace(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    schedule = _schedule(
        seeded_session, target.id, name_suffix='missed', catch_up_grace_minutes=0,
        next_run_at=NOW - timedelta(minutes=1),
    )
    result = SchedulerService(seeded_session, settings).run_due(NOW)
    assert result['missed'] == 1
    occurrence = seeded_session.scalar(select(ScheduleOccurrence).where(ScheduleOccurrence.schedule_id == schedule.id))
    assert occurrence.status is ScheduleOccurrenceStatus.MISSED
    assert seeded_session.scalar(
        select(func.count()).select_from(JobQueueItem).where(JobQueueItem.occurrence_id == occurrence.id)
    ) == 0


def test_worker_processes_simulated_backup_end_to_end(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    _schedule(
        seeded_session, target.id, name_suffix='backup', task_type=AutomationTaskType.BACKUP_FULL,
    )
    before = seeded_session.scalar(select(func.count()).select_from(BackupJob))
    response = AutomationService(seeded_session, settings).run_once(NOW)
    seeded_session.expire_all()
    after = seeded_session.scalar(select(func.count()).select_from(BackupJob))
    item = seeded_session.scalar(select(JobQueueItem).where(JobQueueItem.status == QueueJobStatus.COMPLETED))
    occurrence = seeded_session.scalar(select(ScheduleOccurrence).where(ScheduleOccurrence.status == ScheduleOccurrenceStatus.COMPLETED))
    assert response.enqueued == 1
    assert response.processed == 1
    assert response.queue_status is QueueJobStatus.COMPLETED
    assert after == before + 1
    assert item.result.startswith('simulated_backup_completed:')
    assert occurrence is not None


def test_recovery_of_due_schedules_is_manual(seeded_session, settings):
    target = seeded_session.scalar(select(System).where(System.name == 'Sede Demo'))
    _schedule(seeded_session, target.id, name_suffix='recovery-due')
    result = JobRecoveryService(seeded_session, settings).recover_due_schedules(NOW)
    assert result['enqueued'] == 1
    assert settings.simulated_only is True


def test_schedule_api_crud_preview_and_validation(seeded_client):
    systems = seeded_client.get('/api/v1/systems', params={'page_size': 1}).json()['items']
    system_id = systems[0]['id']
    payload = {
        'system_id': system_id,
        'name': 'Nightly API schedule',
        'kind': 'DAILY',
        'timezone': 'Europe/Madrid',
        'local_time': '02:30',
        'task_type': 'BACKUP_FULL',
        'priority': 60,
        'catch_up_grace_minutes': 30,
    }
    created = seeded_client.post('/api/v1/schedules', json=payload)
    assert created.status_code == 201, created.text
    schedule = created.json()
    assert schedule['next_run_at'] is not None
    assert schedule['timezone'] == 'Europe/Madrid'

    listing = seeded_client.get('/api/v1/schedules', params={'system_id': system_id})
    assert listing.status_code == 200
    items = listing.json()['items']
    assert listing.json()['total'] >= 1
    assert any(item['id'] == schedule['id'] for item in items)

    duplicate = seeded_client.post('/api/v1/schedules', json=payload)
    assert duplicate.status_code == 409
    assert duplicate.json()['error']['code'] == 'duplicate_schedule_name'

    second = seeded_client.post('/api/v1/schedules', json={**payload, 'name': 'Second API schedule'})
    assert second.status_code == 201
    renamed = seeded_client.patch(
        f"/api/v1/schedules/{second.json()['id']}",
        json={'name': schedule['name']},
    )
    assert renamed.status_code == 409
    assert renamed.json()['error']['code'] == 'duplicate_schedule_name'

    invalid = seeded_client.post('/api/v1/schedules', json={**payload, 'name': 'Invalid TZ', 'timezone': 'Mars/Olympus'})
    assert invalid.status_code == 422
    invalid_time = seeded_client.post('/api/v1/schedules', json={**payload, 'name': 'Invalid time', 'local_time': '25:00'})
    assert invalid_time.status_code == 422

    preview_response = seeded_client.post(
        '/api/v1/schedules/preview',
        json={'kind': 'INTERVAL', 'interval_minutes': 30, 'count': 4},
    )
    assert preview_response.status_code == 200
    assert len(preview_response.json()['runs']) == 4

    updated = seeded_client.patch(
        f"/api/v1/schedules/{schedule['id']}",
        json={'enabled': False, 'name': 'Nightly API schedule disabled'},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()['enabled'] is False
    assert updated.json()['next_run_at'] is None

    conflict = seeded_client.patch(
        f"/api/v1/schedules/{schedule['id']}",
        json={'kind': 'WEEKLY'},
    )
    assert conflict.status_code == 409
    assert conflict.json()['error']['code'] == 'invalid_schedule'


def test_manual_tick_api_jobs_history_and_summary(application):
    with application.state.session_factory() as session:
        seed_demo(session)
        target = session.scalar(select(System).where(System.name == 'Sede Demo'))
        schedule = _schedule(
            session, target.id, name_suffix='api-tick',
            next_run_at=utcnow() - timedelta(minutes=1),
        )
        schedule_id = str(schedule.id)
    with TestClient(application) as client:
        authenticate_client(client, application)
        tick = client.post('/api/v1/automation/run')
        assert tick.status_code == 200, tick.text
        assert tick.json()['processed'] == 1
        jobs = client.get('/api/v1/automation/jobs', params={'status': 'COMPLETED'})
        assert jobs.status_code == 200, jobs.text
        assert jobs.json()['total'] == 1
        history = client.get('/api/v1/automation/history', params={'schedule_id': schedule_id})
        assert history.status_code == 200, history.text
        assert history.json()['total'] == 1
        summary = client.get('/api/v1/automation/summary')
        assert summary.status_code == 200, summary.text
        assert summary.json()['simulated'] is True
        assert summary.json()['occurrences_completed'] == 2
