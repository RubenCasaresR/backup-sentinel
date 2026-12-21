"""Phase 7.3.1 regressions: account references, restore eligibility and seed consistency."""
import uuid
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from backend.app.core.time import as_utc
from backend.app.models.entities import BackupArtifact, BackupSchedule, HostingAccount
from backend.app.models.enums import CatalogStatus, VerificationStatus
from backend.app.services.demo import demo_id

ELIGIBLE_FILTERS = {
    'page': 1,
    'page_size': 100,
    'verification_status': 'VERIFIED',
    'authenticity_status': 'VERIFIED',
    'encryption_status': 'ENCRYPTED',
}
VALID_REFERENCE = 'secret-ref://demo/servicio-demo-ftps'


def _account_payload(**updates):
    payload = {
        'name': 'Servicio Demo',
        'provider': 'NEUBOX',
        'host': 'servicio-demo.example',
        'connection_protocol': 'FTPS',
        'credentials_reference': VALID_REFERENCE,
        'status': 'ACTIVE',
    }
    payload.update(updates)
    return payload


def _systems(client):
    response = client.get('/api/v1/systems', params={'page': 1, 'page_size': 100, 'status': 'ACTIVE'})
    assert response.status_code == 200, response.text
    return {item['name']: item['id'] for item in response.json()['items']}


def test_phase731_valid_account_reference_creates_and_persists(client, db_session):
    created = client.post('/api/v1/hosting-accounts', json=_account_payload())
    assert created.status_code == 201, created.text
    body = created.json()
    assert body['credentials_configured'] is True
    assert 'credentials_reference' not in body
    assert client.get(f"/api/v1/hosting-accounts/{body['id']}").status_code == 200
    account = db_session.get(HostingAccount, uuid.UUID(body['id']))
    assert account is not None
    assert account.credentials_reference == VALID_REFERENCE
    assert db_session.scalar(select(func.count()).select_from(HostingAccount)) == 1


@pytest.mark.parametrize(
    'reference',
    [
        'Servicio Demo-2026!',
        'demo/servicio-demo',
        'ftp://demo/servicio-demo',
        'secret-ref://Demo/Servicio Demo',
        'secret-ref://demo/../secret',
        'secret-ref://demo/',
    ],
)
def test_phase731_invalid_account_reference_is_safe_422_without_partial_records(client, db_session, reference):
    created = client.post('/api/v1/hosting-accounts', json=_account_payload(credentials_reference=reference))
    assert created.status_code == 422, created.text
    body = created.json()
    assert body['error']['message'] == 'Request validation failed'
    detail = body['error']['details'][0]
    assert detail['loc'] == ['body', 'credentials_reference']
    assert 'secret-ref://' in detail['msg']
    assert reference not in created.text
    assert db_session.scalar(select(func.count()).select_from(HostingAccount)) == 0


@pytest.mark.parametrize('host', ['https://servicio-demo.example', 'servicio-demo.example/path', 'user@servicio-demo.example', 'servicio-demo.example:21'])
def test_phase731_invalid_hostname_is_rejected(client, db_session, host):
    created = client.post('/api/v1/hosting-accounts', json=_account_payload(host=host))
    assert created.status_code == 422
    assert created.json()['error']['details'][0]['loc'] == ['body', 'host']
    assert db_session.scalar(select(func.count()).select_from(HostingAccount)) == 0


def test_phase731_duplicate_account_is_rejected_without_duplicate_rows(client, db_session):
    assert client.post('/api/v1/hosting-accounts', json=_account_payload()).status_code == 201
    duplicate = client.post('/api/v1/hosting-accounts', json=_account_payload())
    assert duplicate.status_code == 409
    assert db_session.scalar(select(func.count()).select_from(HostingAccount)) == 1


def test_phase731_restore_eligibility_filters_match_seeded_systems(seeded_client):
    systems = _systems(seeded_client)
    expected = {
        'Sede Demo': 1,
        'Negocio Demo': 1,
        'Sistema empresarial Demo': 1,
        'HelpDesk': 0,
        'Sitio web Demo': 0,
    }
    for name, total in expected.items():
        response = seeded_client.get(
            '/api/v1/backups',
            params={**ELIGIBLE_FILTERS, 'system_id': systems[name]},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body['total'] == total, name
        for artifact in body['items']:
            assert artifact['verification_status'] == 'VERIFIED'
            assert artifact['authenticity_status'] == 'VERIFIED'
            assert artifact['encryption_status'] == 'ENCRYPTED'
            assert artifact['catalog_status'] not in {'INVALID', 'MISSING'}


def test_phase731_eligible_artifacts_create_simulated_requests_and_persist(seeded_client):
    systems = _systems(seeded_client)
    for name in ('Sede Demo', 'Negocio Demo', 'Sistema empresarial Demo'):
        backups = seeded_client.get(
            '/api/v1/backups', params={**ELIGIBLE_FILTERS, 'system_id': systems[name]},
        ).json()['items']
        assert len(backups) == 1
        created = seeded_client.post('/api/v1/restorations', json={
            'backup_artifact_id': backups[0]['id'],
            'authorized_destination': f'restore/{name.lower().replace(" ", "-")}',
        })
        assert created.status_code == 201, created.text
        body = created.json()
        assert body['status'] == 'REQUESTED'
        assert body['verification_result'] == 'VERIFIED'
        assert body['execution_mode'] == 'SIMULATED'
        fetched = seeded_client.get(f"/api/v1/restorations/{body['id']}")
        assert fetched.status_code == 200
        assert fetched.json()['backup_artifact_id'] == backups[0]['id']


def test_phase731_pending_verification_is_blocked(seeded_client):
    systems = _systems(seeded_client)
    pending = seeded_client.get(
        '/api/v1/backups',
        params={'page': 1, 'page_size': 100, 'system_id': systems['HelpDesk'], 'verification_status': 'PENDING'},
    ).json()['items']
    assert len(pending) == 1
    created = seeded_client.post('/api/v1/restorations', json={
        'backup_artifact_id': pending[0]['id'],
        'authorized_destination': 'restore/pending',
    })
    assert created.status_code == 201
    body = created.json()
    assert body['status'] == 'BLOCKED'
    assert body['verification_result'] == 'BLOCKED'
    assert body['result'] == 'artifact_not_verified'


def test_phase731_invalid_catalog_artifact_is_blocked(seeded_client, db_session):
    artifact = db_session.get(BackupArtifact, demo_id('artifact:sede-demo'))
    assert artifact is not None
    artifact.catalog_status = CatalogStatus.INVALID
    db_session.commit()
    created = seeded_client.post('/api/v1/restorations', json={
        'backup_artifact_id': str(artifact.id),
        'authorized_destination': 'restore/invalid-catalog',
    })
    assert created.status_code == 201
    assert created.json()['status'] == 'BLOCKED'
    assert created.json()['verification_result'] == 'BLOCKED'


def test_phase731_seeded_weekly_schedule_matches_monday_at_0300_utc(seeded_session):
    schedule = seeded_session.get(BackupSchedule, demo_id('schedule:negocio-demo'))
    assert schedule is not None
    assert schedule.enabled is True
    next_run = as_utc(schedule.next_run_at).astimezone(ZoneInfo('UTC'))
    assert next_run.weekday() == 0
    assert (next_run.hour, next_run.minute) == (3, 0)
    assert as_utc(schedule.next_run_at) > as_utc(schedule.last_run_at)
    assert as_utc(schedule.next_run_at) > datetime.now(UTC)


def test_phase731_seeded_storage_values_remain_independent_and_explicit(seeded_client):
    storage = seeded_client.get('/api/v1/dashboard/summary').json()['storage']
    configured = 12 * 1024**3
    available = int(5.2 * 1024**3) + int(3.6 * 1024**3)
    used = 754 * 1024**2
    assert storage['configured_capacity_bytes'] == configured
    assert storage['available_bytes'] == available
    assert storage['used_bytes'] == used
    assert storage['verified_bytes'] == (180 + 420 + 64) * 1024**2
    assert storage['used_bytes'] != configured - available
    assert storage['capacity_verified'] is False
    assert storage['simulated'] is True
    assert storage['note']


def test_phase731_pending_artifact_is_not_considered_eligible(seeded_client):
    artifact = seeded_client.get(
        '/api/v1/backups', params={'verification_status': VerificationStatus.PENDING.value},
    ).json()['items'][0]
    assert artifact['verification_status'] == 'PENDING'
    response = seeded_client.get(
        '/api/v1/backups',
        params={**ELIGIBLE_FILTERS, 'system_id': artifact['system_id']},
    )
    assert response.status_code == 200
    assert response.json()['total'] == 0
