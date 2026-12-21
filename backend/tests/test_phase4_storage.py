"""Phase 4 storage engine tests using only small local fixtures."""
import hashlib
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select

from backend.app.core.errors import APIError
from backend.app.core.time import utcnow
from backend.app.models.entities import (
    BackupArtifact,
    BackupCopy,
    StorageCapacitySnapshot,
    StorageReconciliationReport,
)
from backend.app.models.enums import (
    AuthenticityStatus,
    CatalogStatus,
    EncryptionStatus,
    ExecutionMode,
    JobType,
    RecoveryStatus,
    VerificationStatus,
)
from backend.app.security.auth import Principal, Role
from backend.app.services.storage_engine import (
    BackupCatalogService,
    ReplicationService,
)
from backend.tests.factories import (
    create_account,
    create_job,
    create_policy,
    create_system,
)

MIB = 1024 * 1024
PRINCIPAL = Principal('pytest', (Role.ADMIN,))


def _location_payload(name='Primary Storage', reference='repository/primary', **updates):
    payload = {
        'name': name,
        'storage_type': 'LOCAL',
        'root_alias': 'primary',
        'location_reference': reference,
        'configured_capacity_bytes': 8 * MIB,
        'total_bytes': 8 * MIB,
        'available_bytes': 8 * MIB,
        'reserved_bytes': 0,
        'minimum_free_bytes': 0,
        'is_primary': True,
    }
    payload.update(updates)
    return payload


def _create_location(client, name='Primary Storage', reference='repository/primary', **updates):
    response = client.post('/api/v1/storage', json=_location_payload(name=name, reference=reference, **updates))
    assert response.status_code == 201, response.text
    return response.json()


def _location_path(settings, landing, reference='repository/primary'):
    roots = dict(settings.storage_roots)
    return Path(roots[landing]) / reference


def _system(client):
    account = create_account(client)
    return create_system(client, account['id'])


def _file(path, payload=b'small authorized fixture'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def _register_artifact(application, settings, system_id, location_id, reference='artifact.bin', payload=b'catalog fixture'):
    with application.state.session_factory() as session:
        return BackupCatalogService(session, settings).register_from_file(
            uuid.UUID(str(system_id)),
            uuid.UUID(str(location_id)),
            reference,
            PRINCIPAL,
            request_id='test-request',
        )


def _direct_artifact(session, system_id, location_id, days, suffix, size=1024, pinned=False, policy_id=None):
    created = utcnow() - timedelta(days=days)
    artifact = BackupArtifact(
        system_id=system_id,
        retention_policy_id=policy_id,
        storage_location_id=location_id,
        backup_type=JobType.FULL,
        size_bytes=size,
        sha256=hashlib.sha256(f'{suffix}:{days}'.encode()).hexdigest(),
        encryption_status=EncryptionStatus.ENCRYPTED,
        authenticity_status=AuthenticityStatus.VERIFIED,
        verification_status=VerificationStatus.VERIFIED,
        catalog_status=CatalogStatus.CATALOGED,
        recovery_status=RecoveryStatus.NOT_REQUESTED,
        storage_reference=f'retention/{suffix}.age',
        manifest_version='1',
        key_id='fixture-key',
        physical_expected=False,
        is_pinned=pinned,
        pin_reason='test pin' if pinned else None,
        execution_mode=ExecutionMode.SIMULATED,
        created_at=created,
    )
    session.add(artifact)
    session.commit()
    return artifact


def test_21_storage_crud_validation_and_audit(storage_client, storage_session, storage_settings):
    created = _create_location(storage_client)
    assert created['status'] == 'AVAILABLE'
    assert _location_path(storage_settings, 'primary').is_dir()

    listing = storage_client.get('/api/v1/storage', params={'root_alias': 'primary', 'is_primary': 'true'})
    assert listing.status_code == 200
    assert listing.json()['total'] == 1
    fetched = storage_client.get(f"/api/v1/storage/{created['id']}")
    assert fetched.status_code == 200

    duplicate = storage_client.post('/api/v1/storage', json=_location_payload(name='Other', reference='repository/primary'))
    assert duplicate.status_code == 409
    assert duplicate.json()['error']['code'] == 'duplicate_storage_location'

    traversal = storage_client.post('/api/v1/storage', json=_location_payload(name='Traversal', reference='../escape'))
    assert traversal.status_code == 422
    absolute = storage_client.post('/api/v1/storage', json=_location_payload(name='Absolute', reference='/tmp/escape'))
    assert absolute.status_code == 422
    unknown_root = storage_client.post('/api/v1/storage', json=_location_payload(name='Unknown', reference='repository/unknown', root_alias='missing'))
    assert unknown_root.status_code == 422
    assert unknown_root.json()['error']['code'] == 'unauthorized_storage_root'
    real = storage_client.post('/api/v1/storage', json=_location_payload(name='Real', reference='repository/real', operation_mode='REAL'))
    assert real.status_code == 403
    assert real.json()['error']['code'] == 'real_operations_disabled'

    patched = storage_client.patch(f"/api/v1/storage/{created['id']}", json={'name': 'Renamed', 'read_only': True})
    assert patched.status_code == 200
    assert patched.json()['name'] == 'Renamed'
    assert patched.json()['status'] == 'READ_ONLY'
    invalid = storage_client.patch(f"/api/v1/storage/{created['id']}", json={'warning_percent': 96})
    assert invalid.status_code == 422
    missing = storage_client.get(f"/api/v1/storage/{uuid.uuid4()}")
    assert missing.status_code == 404

    assert storage_session.scalar(select(func.count()).select_from(StorageCapacitySnapshot)) >= 2
    events = storage_client.get('/api/v1/audit-events', params={'action': 'storage.create'})
    assert events.status_code == 200
    assert events.json()['total'] == 1


@pytest.mark.parametrize(
    ('available', 'status', 'writes_allowed'),
    [
        (8 * MIB, 'AVAILABLE', True),
        (2 * MIB, 'LOW_SPACE', True),
        (int(8 * MIB * 0.1), 'LOW_SPACE', True),
        (0, 'FULL', False),
    ],
)
def test_22_capacity_thresholds(storage_client, storage_session, available, status, writes_allowed):
    created = _create_location(storage_client, name=f'Capacity {available}', available_bytes=available)
    capacity = storage_client.get(f"/api/v1/storage/{created['id']}/capacity")
    assert capacity.status_code == 200
    body = capacity.json()
    assert body['status'] == status
    assert body['writes_allowed'] is writes_allowed
    assert body['simulated'] is True
    assert body['source'] == 'SIMULATED'
    assert storage_session.scalar(select(func.count()).select_from(StorageCapacitySnapshot)) >= 1
    alerts = storage_client.get('/api/v1/storage/alerts').json()
    assert alerts['total'] == (0 if status == 'AVAILABLE' else 1)


@pytest.mark.parametrize(
    ('scenario', 'status', 'writes_allowed'),
    [
        ('connected', 'AVAILABLE', True),
        ('disconnected', 'OFFLINE', False),
        ('read_only', 'READ_ONLY', False),
        ('full', 'FULL', False),
        ('wrong_device', 'UNVERIFIED', False),
        ('mountpoint_without_device', 'OFFLINE', False),
    ],
)
def test_23_external_disk_health_scenarios(storage_client, scenario, status, writes_allowed):
    created = _create_location(storage_client, name=f'Health {scenario}')
    response = storage_client.get(f"/api/v1/storage/{created['id']}/health", params={'scenario': scenario})
    assert response.status_code == 200
    body = response.json()
    assert body['name'] == f'Health {scenario}'
    assert body['scenario'] == scenario
    assert body['status'] == status
    assert body['writes_allowed'] is writes_allowed
    assert body['simulated'] is True
    assert body['notes']


def test_23b_device_identity_mismatch_blocks_warning_capacity(storage_client):
    created = _create_location(
        storage_client,
        name='Wrong Device Storage',
        available_bytes=2 * MIB,
        device_identity='not-the-actual-device',
    )
    assert created['status'] == 'UNVERIFIED'
    capacity = storage_client.get(f"/api/v1/storage/{created['id']}/capacity").json()
    assert capacity['status'] == 'UNVERIFIED'
    assert capacity['writes_allowed'] is False


def test_24_storage_summary_usage_and_job_integration(storage_client):
    created = _create_location(storage_client)
    system = _system(storage_client)
    job = create_job(storage_client, system['id'])
    simulated = storage_client.post(f"/api/v1/jobs/{job['id']}/simulate", json={'scenario': 'success', 'artifact_size_bytes': 1024})
    assert simulated.status_code == 200, simulated.text
    artifact = simulated.json()['artifact']
    assert artifact['storage_location_id'] == created['id']

    summary = storage_client.get('/api/v1/storage/summary')
    assert summary.status_code == 200
    body = summary.json()
    assert body['mode'] == 'SIMULATED'
    assert body['locations_total'] == 1
    assert body['backups_total'] == 1
    assert body['copies_total'] == 0
    assert body['retention_candidates'] >= 0
    assert body['locations'][0]['id'] == created['id']

    usage = storage_client.get('/api/v1/storage/usage-by-system')
    assert usage.status_code == 200
    items = usage.json()['items']
    assert len(items) == 1
    assert items[0]['system_id'] == system['id']
    assert items[0]['backups_count'] == 1
    assert items[0]['primary_bytes'] == 1024

    filtered = storage_client.get('/api/v1/backups', params={
        'storage_location_id': created['id'], 'catalog_status': 'CATALOGED',
        'backup_type': 'FULL', 'is_pinned': 'false',
    })
    assert filtered.status_code == 200
    assert filtered.json()['total'] == 1
    assert storage_client.get(f"/api/v1/backups/{artifact['id']}/copies").json()['total'] == 0


def test_25_retention_preview_protects_minimum_and_pinned(storage_client, storage_session):
    created = _create_location(storage_client)
    system = _system(storage_client)
    policy = create_policy(storage_client, system['id'], minimum_copies=2, retention_days=30, weekly_retention_weeks=8, monthly_retention_months=12)
    old = _direct_artifact(storage_session, uuid.UUID(system['id']), uuid.UUID(created['id']), 500, 'old', size=2048, policy_id=uuid.UUID(policy['id']))
    latest = _direct_artifact(storage_session, uuid.UUID(system['id']), uuid.UUID(created['id']), 1, 'latest', size=1024, policy_id=uuid.UUID(policy['id']))
    second = _direct_artifact(storage_session, uuid.UUID(system['id']), uuid.UUID(created['id']), 400, 'second', size=512, policy_id=uuid.UUID(policy['id']))
    pinned = _direct_artifact(storage_session, uuid.UUID(system['id']), uuid.UUID(created['id']), 600, 'pinned', size=256, pinned=True, policy_id=uuid.UUID(policy['id']))

    response = storage_client.post('/api/v1/retention/preview', json={'system_id': system['id'], 'dry_run': True})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['dry_run'] is True
    assert body['execution_enabled'] is False
    assert body['deletion_performed'] is False
    retained_ids = {item['artifact_id'] for item in body['retained']}
    candidate_ids = {item['artifact_id'] for item in body['candidates']}
    assert str(latest.id) in retained_ids
    assert str(second.id) in retained_ids
    assert str(pinned.id) in retained_ids
    assert str(old.id) in candidate_ids
    assert body['reclaimable_bytes'] == 2048

    disabled = storage_client.post('/api/v1/retention/preview', json={'system_id': system['id'], 'dry_run': False})
    assert disabled.status_code == 403
    assert disabled.json()['error']['code'] == 'retention_execution_disabled'


def test_26_reconciliation_missing_file_is_persisted(storage_client, storage_application, storage_settings, storage_session):
    created = _create_location(storage_client)
    system = _system(storage_client)
    path = _file(_location_path(storage_settings, 'primary') / 'artifact.bin')
    artifact = _register_artifact(storage_application, storage_settings, system['id'], created['id'])
    assert artifact.physical_expected is True

    path.unlink()
    response = storage_client.post('/api/v1/storage/reconciliation/preview', json={
        'storage_location_id': created['id'], 'include_orphans': False,
    })
    assert response.status_code == 201, response.text
    body = response.json()
    assert body['simulated'] is True
    assert body['status'] == 'PARTIAL'
    assert any(issue['type'] == 'missing_file' for issue in body['issues'])
    assert storage_session.scalar(select(func.count()).select_from(StorageReconciliationReport)) == 1


def test_27_reconciliation_checksum_and_orphan(storage_client, storage_application, storage_settings):
    created = _create_location(storage_client, name='Checksum Storage', reference='repository/checksum')
    system = _system(storage_client)
    source = _file(_location_path(storage_settings, 'primary', 'repository/checksum') / 'artifact.bin')
    _register_artifact(storage_application, storage_settings, system['id'], created['id'])
    source.write_bytes(b'changed bytes!!')
    _file(source.parent / 'orphan.bin', b'not in catalog')

    response = storage_client.post('/api/v1/storage/reconciliation/preview', json={
        'storage_location_id': created['id'], 'include_orphans': True, 'max_files': 20,
    })
    assert response.status_code == 201, response.text
    issue_types = {issue['type'] for issue in response.json()['issues']}
    assert 'checksum_mismatch' in issue_types
    assert 'orphan_file' in issue_types


def test_28_reconciliation_duplicate_hash(storage_client, storage_application, storage_settings):
    created = _create_location(storage_client, name='Duplicate Storage', reference='repository/duplicate')
    system = _system(storage_client)
    root = _location_path(storage_settings, 'primary', 'repository/duplicate')
    _file(root / 'one.bin', b'same content')
    _file(root / 'two.bin', b'same content')
    _register_artifact(storage_application, storage_settings, system['id'], created['id'], reference='one.bin')
    _register_artifact(storage_application, storage_settings, system['id'], created['id'], reference='two.bin')

    response = storage_client.post('/api/v1/storage/reconciliation/preview', json={
        'storage_location_id': created['id'], 'include_orphans': False,
    })
    assert response.status_code == 201, response.text
    assert any(issue['type'] == 'duplicate_artifact' for issue in response.json()['issues'])


def test_29_replication_is_verified_idempotent_and_non_destructive(storage_client, storage_application, storage_settings, storage_session):
    primary = _create_location(storage_client)
    secondary = _create_location(storage_client, name='Secondary Storage', reference='repository/secondary', root_alias='secondary', is_primary=False)
    system = _system(storage_client)
    _file(_location_path(storage_settings, 'primary') / 'artifact.bin', b'replication fixture')
    artifact = _register_artifact(storage_application, storage_settings, system['id'], primary['id'])

    service = ReplicationService(storage_session, storage_settings)
    copy, created = service.replicate(artifact.id, uuid.UUID(secondary['id']), PRINCIPAL)
    assert created is True
    assert copy.status.value == 'VERIFIED'
    target = _location_path(storage_settings, 'secondary', 'repository/secondary') / copy.storage_reference
    assert target.is_file()
    assert target.read_bytes() == b'replication fixture'

    again, created_again = service.replicate(artifact.id, uuid.UUID(secondary['id']), PRINCIPAL)
    assert created_again is False
    assert again.id == copy.id
    assert again.attempts == 1
    copies = storage_client.get(f"/api/v1/backups/{artifact.id}/copies")
    assert copies.status_code == 200
    assert copies.json()['total'] == 1
    assert copies.json()['items'][0]['status'] == 'VERIFIED'

    with pytest.raises(APIError) as error:
        service.replicate(artifact.id, uuid.UUID(primary['id']), PRINCIPAL)
    assert error.value.code == 'same_storage_location'

    third = _create_location(storage_client, name='Failure Storage', reference='repository/failure', is_primary=False)
    with pytest.raises(APIError) as failure:
        service.replicate(artifact.id, uuid.UUID(third['id']), PRINCIPAL, simulate_failure=True)
    assert failure.value.code == 'replication_failed'
    failed = storage_session.scalar(select(BackupCopy).where(BackupCopy.storage_location_id == uuid.UUID(third['id'])))
    assert failed.status == 'FAILED'
    assert not (_location_path(storage_settings, 'primary', 'repository/failure') / failed.storage_reference).exists()


def test_30_storage_rejects_symlink_escape(storage_client, storage_settings):
    root = Path(dict(storage_settings.storage_roots)['primary'])
    root.mkdir(parents=True, exist_ok=True)
    outside = root.parent / 'outside'
    outside.mkdir(exist_ok=True)
    (root / 'unsafe').symlink_to(outside, target_is_directory=True)
    response = storage_client.post('/api/v1/storage', json=_location_payload(name='Symlink', reference='unsafe/escape'))
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'unsafe_storage_path'
