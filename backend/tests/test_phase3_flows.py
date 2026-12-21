"""Phase 3 flows: jobs, simulations, demo data and audit invariants."""
import uuid

import pytest
from sqlalchemy import select

from backend.app.adapters.factory import RealAdaptersDisabled, build_adapters
from backend.app.core.errors import APIError
from backend.app.models.entities import (
    AuditEvent,
    BackupArtifact,
    BackupJob,
    DemoSeed,
    HostingAccount,
    StorageLocation,
    System,
)
from backend.app.models.enums import ExecutionMode, JobStatus
from backend.app.services.simulation import transition_job
from backend.tests.factories import (
    create_account,
    create_job,
    create_policy,
    create_system,
    seed,
)


def test_11_job_success_links_verified_artifact(seeded_client):
    account = create_account(seeded_client)
    system = create_system(seeded_client, account['id'])
    policy = create_policy(seeded_client, system['id'])
    job = create_job(seeded_client, system['id'], policy_id=policy['id'])
    assert job['status'] == 'REQUESTED'
    assert job['execution_mode'] == 'SIMULATED'

    response = seeded_client.post(f"/api/v1/jobs/{job['id']}/simulate", json={'scenario': 'success', 'artifact_size_bytes': 4096})
    assert response.status_code == 200
    body = response.json()
    assert body['job']['status'] == 'COMPLETED'
    assert body['job']['attempts'] == 1
    assert body['mode'] == 'SIMULATED'
    assert body['simulated'] is True
    assert body['provenance'] == 'simulated'
    artifact = body['artifact']
    assert artifact['verification_status'] == 'VERIFIED'
    assert artifact['authenticity_status'] == 'VERIFIED'
    assert artifact['encryption_status'] == 'ENCRYPTED'
    assert artifact['execution_mode'] == 'SIMULATED'
    assert artifact['size_bytes'] == 4096
    assert seeded_client.get(f"/api/v1/backups/{artifact['id']}").status_code == 200

    repeated = seeded_client.post(f"/api/v1/jobs/{job['id']}/simulate", json={'scenario': 'success'})
    assert repeated.status_code == 409
    assert repeated.json()['error']['code'] == 'job_finished'


def test_12_job_failure_incomplete_blocked_and_recovery(seeded_client):
    account = create_account(seeded_client)
    system = create_system(seeded_client, account['id'])
    failure = create_job(seeded_client, system['id'])
    incomplete = create_job(seeded_client, system['id'])
    blocked = create_job(seeded_client, system['id'])

    failed = seeded_client.post(f"/api/v1/jobs/{failure['id']}/simulate", json={'scenario': 'failure'})
    assert failed.status_code == 200
    assert failed.json()['job']['status'] == 'FAILED'
    assert failed.json()['artifact'] is None

    partial = seeded_client.post(f"/api/v1/jobs/{incomplete['id']}/simulate", json={'scenario': 'incomplete'})
    assert partial.status_code == 200
    assert partial.json()['job']['status'] == 'BLOCKED'
    assert partial.json()['job']['result'] == 'simulated_incomplete_transfer'

    stopped = seeded_client.post(f"/api/v1/jobs/{blocked['id']}/simulate", json={'scenario': 'blocked'})
    assert stopped.status_code == 200
    assert stopped.json()['job']['status'] == 'BLOCKED'

    retry = seeded_client.post(f"/api/v1/jobs/{incomplete['id']}/simulate", json={'scenario': 'success'})
    assert retry.status_code == 200
    assert retry.json()['job']['status'] == 'COMPLETED'

    terminal = seeded_client.post(f"/api/v1/jobs/{failure['id']}/simulate", json={'scenario': 'success'})
    assert terminal.status_code == 409
    assert terminal.json()['error']['code'] == 'job_finished'
    assert seeded_client.get('/api/v1/alerts', params={'system_id': system['id']}).json()['total'] == 3


def test_13_job_completion_requires_linked_verified_artifact(client, db_session):
    account = create_account(client)
    system = create_system(client, account['id'])
    job_data = create_job(client, system['id'])
    job = db_session.get(BackupJob, uuid.UUID(job_data['id']))
    job.status = JobStatus.VERIFYING
    db_session.flush()
    with pytest.raises(APIError) as error:
        transition_job(db_session, job, JobStatus.COMPLETED)
    assert error.value.code == 'artifact_not_linked'
    db_session.rollback()


def test_14_restore_success_failure_and_verified_artifact_guard(seeded_client):
    account = create_account(seeded_client)
    system = create_system(seeded_client, account['id'])
    job = create_job(seeded_client, system['id'])
    simulated = seeded_client.post(f"/api/v1/jobs/{job['id']}/simulate", json={'scenario': 'success'})
    artifact_id = simulated.json()['artifact']['id']

    requested = seeded_client.post('/api/v1/restorations', json={'backup_artifact_id': artifact_id, 'authorized_destination': 'restore/verified'})
    assert requested.status_code == 201
    assert requested.json()['status'] == 'REQUESTED'
    assert requested.json()['verification_result'] == 'VERIFIED'
    restore_id = requested.json()['id']
    completed = seeded_client.post(f'/api/v1/restorations/{restore_id}/simulate', json={'scenario': 'success'})
    assert completed.status_code == 200
    assert completed.json()['request']['status'] == 'COMPLETED'
    assert completed.json()['request']['recovery_report_reference']

    failure_source = seeded_client.post('/api/v1/restorations', json={'backup_artifact_id': artifact_id, 'authorized_destination': 'restore/failure'})
    failed = seeded_client.post(f"/api/v1/restorations/{failure_source.json()['id']}/simulate", json={'scenario': 'failure'})
    assert failed.status_code == 200
    assert failed.json()['request']['status'] == 'FAILED'

    pending = seeded_client.get('/api/v1/backups', params={'verification_status': 'PENDING'}).json()['items'][0]
    blocked = seeded_client.post('/api/v1/restorations', json={'backup_artifact_id': pending['id'], 'authorized_destination': 'restore/pending'})
    assert blocked.status_code == 201
    assert blocked.json()['status'] == 'BLOCKED'
    blocked_id = blocked.json()['id']
    retry = seeded_client.post(f'/api/v1/restorations/{blocked_id}/simulate', json={'scenario': 'success'})
    assert retry.status_code == 200
    assert retry.json()['request']['status'] == 'BLOCKED'
    assert retry.json()['request']['result'] == 'artifact_not_verified'


def test_15_real_operations_and_adapters_are_hard_disabled(client):
    account = create_account(client)
    system = create_system(client, account['id'])
    real_job = client.post('/api/v1/jobs', json={'system_id': system['id'], 'execution_mode': 'REAL'})
    assert real_job.status_code == 403
    assert real_job.json()['error']['code'] == 'real_operations_disabled'
    real_restore = client.post('/api/v1/restorations', json={
        'backup_artifact_id': str(uuid.uuid4()), 'authorized_destination': 'restore/real', 'execution_mode': 'REAL',
    })
    assert real_restore.status_code == 403
    with pytest.raises(RealAdaptersDisabled):
        build_adapters(ExecutionMode.REAL)
    assert build_adapters().mode == ExecutionMode.SIMULATED


def test_16_dashboard_is_simulated_and_separates_demo_records(seeded_client):
    response = seeded_client.get('/api/v1/dashboard/summary')
    assert response.status_code == 200
    body = response.json()
    assert body['mode'] == 'SIMULATED'
    assert body['simulated'] is True
    assert body['systems_total'] == 5
    assert body['systems_active'] == 5
    assert body['storage']['simulated'] is True
    assert body['storage']['capacity_verified'] is False
    assert len(body['trends']) == 7
    assert len(body['recent_executions']) <= 5
    assert all(item['execution_mode'] == 'SIMULATED' for item in body['recent_executions'])
    assert sum(body['demo_records'].values()) > 0
    assert sum(body['real_records'].values()) == 0
    assert body['notes']
    assert body['generated_at'].endswith('Z')


def test_17_demo_seed_is_idempotent_fictional_and_binary_free(application, db_session, tmp_path):
    first = seed(db_session)
    second = seed(db_session)
    assert first['seeded'] is True
    assert second['seeded'] is False
    assert first['counts'] == second['counts']
    assert db_session.get(DemoSeed, 'demo-v1') is not None
    assert db_session.scalar(select(System).where(System.is_demo.is_(False))) is None
    assert db_session.scalar(select(BackupArtifact).where(BackupArtifact.is_demo.is_(False))) is None
    for account in db_session.scalars(select(HostingAccount)).all():
        assert account.is_demo is True
        assert account.credentials_reference.startswith('secret-ref://demo/')
    for system in db_session.scalars(select(System)).all():
        assert system.domain.endswith('.example')
    for artifact in db_session.scalars(select(BackupArtifact)).all():
        assert artifact.storage_reference.startswith('demo/')
        assert len(artifact.sha256) == 64
    for location in db_session.scalars(select(StorageLocation)).all():
        assert not location.location_reference.startswith('/')
    assert not list(tmp_path.rglob('*.age'))
    assert not list(tmp_path.rglob('*.zip'))
    assert not list(tmp_path.rglob('*.tar*'))


def test_18_audit_is_append_only_and_carries_request_id(client, db_session):
    created = client.post('/api/v1/hosting-accounts', json={
        'name': 'Audited Account', 'provider': 'NEUBOX', 'host': 'audited.example',
        'connection_protocol': 'FTPS', 'credentials_reference': 'secret-ref://tests/audited',
    })
    assert created.status_code == 201
    request_id = created.headers['x-request-id']
    event = db_session.scalars(select(AuditEvent).where(AuditEvent.action == 'hosting_account.create')).one()
    assert event.request_id == request_id
    assert event.entity_type == 'hosting_account'
    assert event.outcome.value == 'SUCCESS'

    listing = client.get('/api/v1/audit-events', params={'action': 'hosting_account.create'})
    assert listing.status_code == 200
    assert listing.json()['total'] == 1
    assert client.delete(f"/api/v1/hosting-accounts/{created.json()['id']}").status_code == 405
    assert client.patch('/api/v1/audit-events', json={}).status_code == 405


def test_19_simulated_adapters_are_deterministic_and_local():
    bundle = build_adapters()
    system_id = uuid.UUID('11111111-1111-4111-8111-111111111111')
    job_id = uuid.UUID('22222222-2222-4222-8222-222222222222')
    first = bundle.backup.plan(system_id, job_id, 2048)
    second = bundle.backup.plan(system_id, job_id, 2048)
    assert first == second
    assert first.mode == ExecutionMode.SIMULATED
    assert first.provenance == 'simulated'
    assert len(first.sha256) == 64
    assert bundle.transfer.transfer(system_id, job_id, 2048).bytes_transferred == 2048
    verified = bundle.verification.verify(system_id, job_id, first.sha256)
    assert verified.ok and verified.encrypted and verified.authentic and verified.verified
    restored = bundle.restore.restore(uuid.uuid4(), 'restore/deterministic')
    assert restored.ok
    assert restored.report_reference.startswith('simulated-restore-reports/')
    storage = bundle.storage.inspect('repository/primary', 8192, 4096)
    assert storage['provenance'] == 'simulated'
    assert storage['capacity_verified'] is False
