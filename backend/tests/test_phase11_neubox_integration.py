"""Phase 11 NEUBOX pilot repository integration tests."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.app.core.config import Settings
from backend.app.core.time import as_utc
from backend.app.db.base import Base
from backend.app.db.session import create_engine_for
from backend.app.main import create_app
from backend.app.models.entities import (
    AuditEvent,
    BackupArtifact,
    BackupJob,
    BackupSchedule,
    JobQueueItem,
    RestoreRequest,
    ScheduleOccurrence,
    StorageLocation,
    System,
)
from backend.app.models.enums import (
    AutomationTaskType,
    ExecutionMode,
    JobStatus,
    QueueJobStatus,
    RecoveryStatus,
    RestoreStatus,
    RestoreVerification,
)
from backend.app.security.auth import Principal
from backend.app.services.automation import AutomationService
from backend.app.services.dispatcher import (
    AutomationWorker,
    DispatchError,
    JobDispatcher,
)
from backend.app.services.neubox import NeuboxIntegrationService
from backend.app.services.restorations import artifact_is_recoverable
from backend.app.services.scheduler import SchedulerService
from backend.tests.auth_helpers import authenticate_client

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / 'tests'
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from test_neubox_end_to_end import NeuboxLab, run_once
from test_phase1032_php_core import Fixture

NOW = datetime(2026, 2, 10, 12, 0, tzinfo=UTC)


@pytest.fixture(scope='module')
def pilot_repo():
    fixture = Fixture()
    lab = NeuboxLab(fixture)
    lab.start()
    try:
        job_id, _plaintexts, _package = lab.seal_and_publish('DATABASE', 7)
        report = run_once(lab.settings())
        assert report['verified_count'] == 1, report
        yield SimpleNamespace(
            lab=lab,
            fixture=fixture,
            job_id=job_id,
            config_path=lab.config_path,
            repository=lab.repository,
        )
    finally:
        lab.stop()
        shutil.rmtree(fixture.root, ignore_errors=True)


def _settings(tmp_path, repo):
    return Settings(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'neubox.sqlite3'}",
        environment='test',
        neubox_worker_config=str(repo.config_path),
    )


@pytest.fixture()
def configured_app(tmp_path, pilot_repo):
    settings = _settings(tmp_path, pilot_repo)
    engine = create_engine_for(settings.database_url)
    Base.metadata.create_all(engine)
    application = create_app(settings, engine)
    try:
        yield application, settings
    finally:
        engine.dispose()


def _tree_fingerprint(root):
    entries = {}
    for path in sorted(root.rglob('*')):
        stat = os.lstat(path)
        if path.is_file():
            mutable_mtime = path.name.endswith(('-shm', '-wal'))
            entries[str(path.relative_to(root))] = (
                os.stat(path).st_mode,
                stat.st_size,
                None if mutable_mtime else stat.st_mtime_ns,
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        else:
            entries[str(path.relative_to(root))] = (os.stat(path).st_mode, None, None, None)
    return entries


def _make_pilot_schedule(session, system_id, *, task_type=AutomationTaskType.DOWNLOAD_BACKUP, name='NEUBOX test'):
    schedule = BackupSchedule(
        system_id=system_id,
        name=name,
        kind='INTERVAL',
        timezone='UTC',
        interval_minutes=15,
        task_type=task_type,
        execution_mode=ExecutionMode.PILOT,
        priority=50,
        enabled=True,
        max_attempts=3,
        retry_backoff_seconds=0,
        catch_up_grace_minutes=60,
        next_run_at=NOW - timedelta(minutes=1),
        is_demo=False,
    )
    session.add(schedule)
    session.commit()
    return schedule


def test_neubox_settings_require_absolute_paths_and_default_unconfigured(settings):
    with pytest.raises(ValueError, match='neubox_paths_must_be_absolute'):
        Settings(database_url=settings.database_url, environment='test', neubox_worker_config='relative/worker.json')
    with pytest.raises(ValueError, match='neubox_paths_must_be_absolute'):
        Settings(database_url=settings.database_url, environment='test', neubox_repository_root='relative/repo')


def test_unconfigured_neubox_endpoints_are_safe_and_do_not_fail_reads(application):
    with TestClient(application) as client:
        authenticate_client(client, application)
        overview = client.get('/api/v1/neubox/overview')
        assert overview.status_code == 200
        body = overview.json()
        assert body['configured'] is False
        assert body['status'] == 'NOT_CONFIGURED'
        assert body['execution_mode'] == 'PILOT'
        assert body['simulated'] is False
        assert body['limits']['read_only_repository'] is True
        assert body['limits']['restore_execution_enabled'] is False
        assert body['limits']['remote_generation_enabled'] is False
        assert body['limits']['remote_cron_enabled'] is False
        backups = client.get('/api/v1/neubox/backups')
        assert backups.status_code == 200
        assert backups.json()['configured'] is False
        assert backups.json()['items'] == []
        sync = client.post('/api/v1/neubox/sync')
        assert sync.status_code == 503
        assert sync.json()['error']['code'] == 'neubox_not_configured'


def test_neubox_rbac_covers_read_sync_verify_restore_prepare_and_schedules(configured_app, pilot_repo):
    application, _settings = configured_app
    backup_id = pilot_repo.job_id
    with TestClient(application) as viewer:
        authenticate_client(viewer, application, roles=('VIEWER',), username='neubox-viewer')
        assert viewer.get('/api/v1/neubox/overview').status_code == 200
        assert viewer.get('/api/v1/neubox/backups').status_code == 200
        assert viewer.get('/api/v1/neubox/events').status_code == 200
        assert viewer.post('/api/v1/neubox/sync').status_code == 403
        assert viewer.post(f'/api/v1/neubox/backups/{backup_id}/verify').status_code == 403
        assert viewer.post(f'/api/v1/neubox/backups/{backup_id}/restore-preparation').status_code == 403
        assert viewer.post('/api/v1/neubox/schedules', json={}).status_code == 403
    with TestClient(application) as auditor:
        authenticate_client(auditor, application, roles=('AUDITOR',), username='neubox-auditor')
        assert auditor.get('/api/v1/neubox/overview').status_code == 200
        assert auditor.post('/api/v1/neubox/sync').status_code == 403
        assert auditor.post('/api/v1/neubox/schedules', json={}).status_code == 403
    with TestClient(application) as operator:
        authenticate_client(operator, application, roles=('OPERATOR',), username='neubox-operator')
        sync = operator.post('/api/v1/neubox/sync')
        assert sync.status_code == 200, sync.text
        assert sync.json()['registered_count'] == 1
        verify = operator.post(f'/api/v1/neubox/backups/{backup_id}/verify')
        assert verify.status_code == 200, verify.text
        prepare = operator.post(f'/api/v1/neubox/backups/{backup_id}/restore-preparation')
        assert prepare.status_code == 200, prepare.text
        schedule = operator.post(
            '/api/v1/neubox/schedules',
            json={'task_type': 'VERIFY_BACKUP', 'kind': 'INTERVAL', 'interval_minutes': 15},
        )
        assert schedule.status_code == 201, schedule.text
        assert schedule.json()['execution_mode'] == 'PILOT'


def test_neubox_api_sync_verify_restore_prep_events_and_sanitized_responses(configured_app, pilot_repo):
    application, _settings = configured_app
    backup_id = pilot_repo.job_id
    before = _tree_fingerprint(pilot_repo.repository)
    with TestClient(application) as client:
        authenticate_client(client, application)
        before_overview = client.get('/api/v1/neubox/overview')
        assert before_overview.status_code == 200
        assert before_overview.json()['package_count'] == 1
        assert before_overview.json()['verified_package_count'] == 1
        assert before_overview.json()['registered_artifact_count'] == 0
        assert before_overview.json()['simulated'] is False

        sync = client.post('/api/v1/neubox/sync')
        assert sync.status_code == 200, sync.text
        body = sync.json()
        assert body['status'] == 'OK'
        assert body['execution_mode'] == 'PILOT'
        assert body['simulated'] is False
        assert body['remote_operations_enabled'] is False
        assert body['registered_count'] == 1
        assert body['failed_count'] == 0
        package = body['packages'][0]
        assert package['backup_id'] == backup_id
        assert package['artifact_id'] == backup_id
        assert package['registered'] is True
        assert package['execution_mode'] == 'PILOT'
        assert package['backup_type'] == 'DATABASE'
        assert package['ready_for_restore_preparation'] is True
        assert package['state'] == 'VERIFIED'

        repeated = client.post('/api/v1/neubox/sync')
        assert repeated.status_code == 200
        assert repeated.json()['registered_count'] == 0
        assert repeated.json()['reused_count'] == 1

        verify = client.post(f'/api/v1/neubox/backups/{backup_id}/verify')
        assert verify.status_code == 200, verify.text
        verified = verify.json()
        assert verified['status'] == 'VERIFIED'
        assert verified['verified'] is True
        assert verified['simulated'] is False
        assert verified['artifact_updated'] is True
        assert verified['receipt_id']
        assert verified['manifest_sha256'] and verified['signature_sha256']

        prepared = client.post(f'/api/v1/neubox/backups/{backup_id}/restore-preparation')
        assert prepared.status_code == 200, prepared.text
        first = prepared.json()
        assert first['status'] == 'BLOCKED'
        assert first['verification_result'] == 'BLOCKED'
        assert first['execution_mode'] == 'PILOT'
        assert first['provenance'] == 'PILOT'
        assert first['failure_code'] == 'database_restore_requires_controlled_manual_procedure'
        assert first['created'] is True and first['reused'] is False
        assert first['restore_execution_enabled'] is False
        assert first['database_execution_enabled'] is False
        assert first['decryption_enabled'] is False
        assert first['authorized_destination'] == f'restore/neubox-pilot/{backup_id}'
        reused = client.post(f'/api/v1/neubox/backups/{backup_id}/restore-preparation')
        assert reused.status_code == 200
        second = reused.json()
        assert second['restore_request_id'] == first['restore_request_id']
        assert second['created'] is False and second['reused'] is True

        backups = client.get('/api/v1/neubox/backups')
        assert backups.status_code == 200
        listing = backups.json()
        assert listing['status'] == 'DEGRADED'
        assert listing['gaps'] and listing['gaps'][0]['missing_sequences'] == [1, 2, 3, 4, 5, 6]
        assert listing['total'] == 1
        item = listing['items'][0]
        assert item['registered'] is True
        assert item['execution_mode'] == 'PILOT'
        assert item['verification_status'] == 'VERIFIED'
        assert item['recovery_status'] == 'BLOCKED'
        assert item['restore_request_id'] == first['restore_request_id']
        assert item['restore_status'] == 'BLOCKED'
        assert item['ready_for_restore_preparation'] is True

        schedules = client.post(
            '/api/v1/neubox/schedules',
            json={'task_type': 'DOWNLOAD_BACKUP', 'kind': 'INTERVAL', 'interval_minutes': 30},
        )
        assert schedules.status_code == 201, schedules.text
        assert schedules.json()['execution_mode'] == 'PILOT'
        assert schedules.json()['task_type'] == 'DOWNLOAD_BACKUP'

        overview = client.get('/api/v1/neubox/overview')
        assert overview.status_code == 200
        summary = overview.json()
        assert summary['status'] == 'DEGRADED'
        assert summary['gaps'] and summary['gaps'][0]['site_id'] == 'site_fixture'
        assert summary['registered_artifact_count'] == 1
        assert summary['restore_request_count'] == 1
        assert summary['blocked_restore_request_count'] == 1
        assert len(summary['schedules']) == 1
        assert summary['last_sync_at'] is not None
        assert len(summary['recent_events']) >= 1

        events = client.get('/api/v1/neubox/events?limit=100')
        assert events.status_code == 200
        actions = {event['action'] for event in events.json()}
        assert {
            'neubox.sync',
            'neubox.package_registered',
            'neubox.verify',
            'neubox.restore.prepare',
            'neubox.schedule.created',
        } <= actions

        serialized = json.dumps(
            [before_overview.json(), body, verified, first, listing, summary, events.json()],
            default=str,
        )
        assert str(pilot_repo.repository) not in serialized
        assert str(pilot_repo.fixture.root) not in serialized
        assert str(pilot_repo.config_path) not in serialized
        assert 'password_file' not in serialized
        assert 'ack_private_key' not in serialized
        assert 'plaintext_content' not in serialized

    assert _tree_fingerprint(pilot_repo.repository) == before


def test_neubox_service_persists_pilot_catalog_and_rejects_simulation_restore(configured_app, pilot_repo):
    application, settings = configured_app
    principal = Principal('neubox-test')
    with application.state.session_factory() as session:
        service = NeuboxIntegrationService(session, settings)
        result = service.sync(principal, request_id='neubox-test-sync')
        assert result.status == 'OK'
        artifact_id = uuid.UUID(pilot_repo.job_id)
        artifact = session.get(BackupArtifact, artifact_id)
        assert artifact is not None
        assert artifact.execution_mode is ExecutionMode.PILOT
        assert artifact.is_demo is False
        assert artifact_is_recoverable(artifact) is False
        job = session.scalar(select(BackupJob).where(BackupJob.backup_artifact_id == artifact.id))
        assert job is not None
        assert job.execution_mode is ExecutionMode.PILOT
        assert job.status is JobStatus.COMPLETED
        assert job.result == 'neubox_pilot_package_verified'
        location = session.get(StorageLocation, artifact.storage_location_id)
        assert location is not None
        assert location.read_only is True
        assert location.operation_mode is ExecutionMode.PILOT

        prepared = service.prepare_restore(pilot_repo.job_id, principal, request_id='neubox-test-prepare')
        assert prepared.status is RestoreStatus.BLOCKED
        assert prepared.verification_result is RestoreVerification.BLOCKED
        request = session.get(RestoreRequest, prepared.restore_request_id)
        assert request is not None
        assert request.execution_mode is ExecutionMode.PILOT
        assert request.provenance == 'PILOT'
        assert request.files_restored == 0
        assert request.bytes_restored == 0
        assert request.completed_at is None
        artifact = session.get(BackupArtifact, artifact_id)
        assert artifact.recovery_status is RecoveryStatus.BLOCKED
        assert artifact_is_recoverable(artifact) is False
        assert session.scalar(select(func.count()).select_from(RestoreRequest)) == 1
        audits = session.scalars(select(AuditEvent).where(AuditEvent.action == 'neubox.restore.prepare')).all()
        assert audits and audits[-1].details['restore_executed'] is False
        assert audits[-1].details['database_executed'] is False


def test_scheduler_blocks_pilot_until_authorized_and_creates_bounded_local_queue_items(configured_app, pilot_repo):
    application, settings = configured_app
    principal = Principal('neubox-scheduler-test')
    with application.state.session_factory() as session:
        service = NeuboxIntegrationService(session, settings)
        service.sync(principal)
        system = session.scalar(select(System).where(System.name == 'site_fixture · source_fixture'))
        assert system is not None
        schedule = _make_pilot_schedule(
            session, system.id, task_type=AutomationTaskType.DOWNLOAD_BACKUP, name='NEUBOX download test'
        )
        denied = SchedulerService(session, settings).run_due(NOW)
        assert denied['blocked_pilot'] == 1
        assert denied['enqueued_pilot'] == 0
        assert session.scalar(select(func.count()).select_from(JobQueueItem)) == 0
        session.refresh(schedule)
        assert as_utc(schedule.next_run_at) == NOW - timedelta(minutes=1)

        allowed = SchedulerService(session, settings).run_due(NOW, pilot_authorized=True)
        assert allowed['enqueued_pilot'] == 1
        assert allowed['blocked_pilot'] == 0
        occurrence = session.scalar(select(ScheduleOccurrence).where(ScheduleOccurrence.schedule_id == schedule.id))
        item = session.scalar(select(JobQueueItem).where(JobQueueItem.occurrence_id == occurrence.id))
        assert occurrence.status.value == 'QUEUED'
        assert item.status is QueueJobStatus.QUEUED
        assert item.is_simulated is False
        assert item.real_operations_blocked is True
        assert item.backup_job_id is None
        assert item.payload['execution_mode'] == 'PILOT'
        assert item.payload['neubox_local_only'] is True
        assert 'backup_job_id' not in item.payload
        session.refresh(schedule)
        assert as_utc(schedule.next_run_at) == NOW + timedelta(minutes=14)
        actions = set(session.scalars(select(AuditEvent.action)).all())
        assert 'neubox.occurrence.created' in actions
        assert 'neubox.job.enqueued' in actions

        worker = AutomationWorker(session, settings)
        processed = worker.process_one(NOW + timedelta(seconds=1))
        assert processed is not None
        assert processed.status is QueueJobStatus.COMPLETED
        assert processed.result.startswith('neubox_sync_completed:')
        assert processed.attempts == 1
        occurrence = session.get(ScheduleOccurrence, occurrence.id)
        assert occurrence.status.value == 'COMPLETED'


def test_automation_tick_runs_pilot_sync_and_verify_without_remote_cron(configured_app, pilot_repo):
    application, settings = configured_app
    principal = Principal('neubox-automation-test')
    with application.state.session_factory() as session:
        service = NeuboxIntegrationService(session, settings)
        assert service.sync(principal).status == 'OK'
        system = session.scalar(select(System).where(System.name == 'site_fixture · source_fixture'))
        assert system is not None
        for task_type, name in (
            (AutomationTaskType.DOWNLOAD_BACKUP, 'NEUBOX tick sync'),
            (AutomationTaskType.VERIFY_BACKUP, 'NEUBOX tick verify'),
        ):
            _make_pilot_schedule(session, system.id, task_type=task_type, name=name)
        first = AutomationService(session, settings).run_once(now=NOW)
        assert first.enqueued == 2
        assert first.processed == 1
        assert first.queue_status is QueueJobStatus.COMPLETED
        second = AutomationService(session, settings).run_once(now=NOW + timedelta(seconds=1))
        assert second.processed == 1
        assert second.queue_status is QueueJobStatus.COMPLETED
        results = {first.result, second.result}
        assert any(result.startswith('neubox_sync_completed:') for result in results)
        assert any(result.startswith('neubox_verify_completed:') for result in results)
        actions = session.scalars(select(AuditEvent.action)).all()
        assert 'neubox.sync' in actions
        assert 'neubox.verify' in actions
        assert not any('cron' in action for action in actions)
        assert session.scalar(select(func.count()).select_from(BackupSchedule)) == 2


def test_dispatcher_rejects_invalid_pilot_items(configured_app, pilot_repo):
    application, settings = configured_app
    with application.state.session_factory() as session:
        base = {
            'task_type': AutomationTaskType.DOWNLOAD_BACKUP,
            'status': QueueJobStatus.QUEUED,
            'priority': 50,
            'available_at': NOW,
            'attempts': 0,
            'max_attempts': 3,
            'payload': {'execution_mode': 'PILOT', 'neubox_local_only': True},
            'is_demo': False,
        }
        simulated = JobQueueItem(
            idempotency_key='pilot-simulated',
            is_simulated=True,
            real_operations_blocked=True,
            **base,
        )
        session.add(simulated)
        session.commit()
        with pytest.raises(DispatchError) as error:
            JobDispatcher(session, settings).dispatch(simulated)
        assert error.value.code == 'invalid_pilot_item'

        real_unblocked = JobQueueItem(
            idempotency_key='pilot-real-unblocked',
            is_simulated=False,
            real_operations_blocked=False,
            **base,
        )
        session.add(real_unblocked)
        session.commit()
        with pytest.raises(DispatchError) as error:
            JobDispatcher(session, settings).dispatch(real_unblocked)
        assert error.value.code == 'real_operations_not_blocked'

        unsupported = JobQueueItem(
            idempotency_key='pilot-unsupported',
            task_type=AutomationTaskType.AGENT_CHECK,
            status=QueueJobStatus.QUEUED,
            priority=50,
            available_at=NOW,
            attempts=0,
            max_attempts=3,
            payload={'execution_mode': 'PILOT'},
            is_simulated=False,
            real_operations_blocked=True,
            is_demo=False,
        )
        session.add(unsupported)
        session.commit()
        with pytest.raises(DispatchError) as error:
            JobDispatcher(session, settings).dispatch(unsupported)
        assert error.value.code == 'pilot_task_unsupported'


def test_pilot_schedule_endpoint_rejects_unsupported_tasks_and_requires_prior_sync(configured_app, pilot_repo):
    application, _settings = configured_app
    with TestClient(application) as client:
        authenticate_client(client, application)
        before_sync = client.post(
            '/api/v1/neubox/schedules',
            json={'task_type': 'VERIFY_BACKUP', 'kind': 'INTERVAL', 'interval_minutes': 15},
        )
        assert before_sync.status_code == 409
        assert before_sync.json()['error']['code'] == 'neubox_artifact_not_registered'
        invalid = client.post(
            '/api/v1/neubox/schedules',
            json={'task_type': 'AGENT_CHECK', 'kind': 'INTERVAL', 'interval_minutes': 15},
        )
        assert invalid.status_code == 422
        assert client.post('/api/v1/neubox/sync').status_code == 200
        invalid_after = client.post(
            '/api/v1/neubox/schedules',
            json={'task_type': 'AGENT_CHECK', 'kind': 'INTERVAL', 'interval_minutes': 15},
        )
        assert invalid_after.status_code == 422
