"""Phase 3 API contract, validation and security tests."""
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.core.config import Settings
from backend.app.db.base import Base
from backend.app.db.session import create_engine_for
from backend.app.main import create_app
from backend.app.models.entities import AuditEvent, HostingAccount
from backend.tests.factories import (
    account_payload,
    create_account,
    create_policy,
    create_system,
    system_payload,
)


def test_01_health_openapi_and_security_headers(client):
    response = client.get('/health')
    assert response.status_code == 200
    body = response.json()
    assert body['status'] == 'ok'
    assert body['mode'] == 'SIMULATED'
    assert body['simulated_only'] is True
    assert body['real_operations_enabled'] is False
    assert body['database_ok'] is True
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert response.headers['x-request-id']

    openapi = client.get('/openapi.json')
    assert openapi.status_code == 200
    paths = openapi.json()['paths']
    assert '/api/v1/hosting-accounts' in paths
    assert '/api/v1/jobs/{job_id}/simulate' in paths
    assert '/api/v1/dashboard/summary' in paths
    responses = paths['/api/v1/hosting-accounts']['post']['responses']
    assert responses['422']['content']['application/json']['schema']['$ref'] == '#/components/schemas/ErrorEnvelope'
    assert 'default' in responses


def test_02_authentication_is_fail_closed(tmp_path):
    url = f"sqlite+pysqlite:///{tmp_path / 'auth.sqlite3'}"
    settings = Settings(database_url=url, environment='test', auth_mode='enabled')
    engine = create_engine_for(url)
    Base.metadata.create_all(engine)
    app = create_app(settings, engine)
    with TestClient(app) as client:
        response = client.post('/api/v1/hosting-accounts', json=account_payload())
        assert response.status_code == 401
        assert response.json()['error']['code'] == 'authentication_required'
        assert response.json()['request_id']
    engine.dispose()


def test_03_credentials_are_write_only_and_redacted_from_audit(client, db_session):
    created = create_account(client)
    assert created['credentials_configured'] is True
    assert 'credentials_reference' not in created
    listing = client.get('/api/v1/hosting-accounts')
    assert listing.status_code == 200
    assert 'secret-ref://tests/account' not in listing.text

    account = db_session.get(HostingAccount, uuid.UUID(created['id']))
    assert account.credentials_reference == 'secret-ref://tests/account'
    events = db_session.scalars(select(AuditEvent)).all()
    assert any(event.action == 'hosting_account.create' for event in events)
    assert all('secret-ref://' not in str(event.details) for event in events)


def test_04_host_account_validation_and_duplicates(client):
    created = create_account(client)
    duplicate = client.post('/api/v1/hosting-accounts', json=account_payload(host='other.example'))
    assert duplicate.status_code == 409
    assert duplicate.json()['error']['code'] == 'duplicate_hosting_account'

    invalid_host = client.post('/api/v1/hosting-accounts', json=account_payload(name='URL Account', host='https://evil.example'))
    assert invalid_host.status_code == 422
    assert invalid_host.json()['error']['code'] == 'validation_error'
    assert 'credentials_reference' not in invalid_host.text

    invalid_secret = client.post('/api/v1/hosting-accounts', json=account_payload(name='Bad Secret', credentials_reference='plain-text'))
    assert invalid_secret.status_code == 422

    patched = client.patch(f"/api/v1/hosting-accounts/{created['id']}", json={'name': 'Renamed Account', 'status': 'UNVERIFIED'})
    assert patched.status_code == 200
    assert patched.json()['name'] == 'Renamed Account'
    assert patched.json()['status'] == 'UNVERIFIED'
    filtered = client.get('/api/v1/hosting-accounts', params={'provider': 'NEUBOX', 'status': 'UNVERIFIED'})
    assert filtered.status_code == 200
    assert filtered.json()['total'] == 1


def test_05_system_validation_and_duplicates(client):
    account = create_account(client)
    system = create_system(client, account['id'])
    duplicate_name = client.post('/api/v1/systems', json=system_payload(account['id'], domain='other.example'))
    assert duplicate_name.status_code == 409
    assert duplicate_name.json()['error']['code'] == 'duplicate_system_name'
    duplicate_domain = client.post('/api/v1/systems', json=system_payload(account['id'], name='Other System'))
    assert duplicate_domain.status_code == 409
    assert duplicate_domain.json()['error']['code'] == 'duplicate_system_domain'

    traversal = client.post('/api/v1/systems', json=system_payload(account['id'], name='Traversal', domain='traversal.example', authorized_directories=['../etc']))
    assert traversal.status_code == 422
    invalid_domain = client.post('/api/v1/systems', json=system_payload(account['id'], name='Bad Domain', domain='https://evil.example'))
    assert invalid_domain.status_code == 422

    other = create_system(client, account['id'], name='Other System', domain='other.example')
    conflict = client.patch(f"/api/v1/systems/{system['id']}", json={'name': other['name']})
    assert conflict.status_code == 409
    patched = client.patch(f"/api/v1/systems/{system['id']}", json={'criticality': 'HIGH'})
    assert patched.status_code == 200
    assert patched.json()['criticality'] == 'HIGH'


def test_06_policy_validation_duplicate_and_disabled_system(client):
    account = create_account(client)
    system = create_system(client, account['id'])
    policy = create_policy(client, system['id'])
    assert policy['enabled'] is True
    fetched = client.get(f"/api/v1/policies/{policy['id']}")
    assert fetched.status_code == 200
    assert fetched.json()['name'] == policy['name']

    duplicate = client.post('/api/v1/policies', json={'system_id': system['id'], 'name': policy['name'], 'storage_budget_bytes': 1})
    assert duplicate.status_code == 409
    assert duplicate.json()['error']['code'] == 'duplicate_policy'

    invalid_window = client.post('/api/v1/policies', json={
        'system_id': system['id'], 'name': 'Bad Window', 'storage_budget_bytes': 1,
        'allowed_window': {'start': '06:00', 'end': '05:00', 'timezone': 'UTC'},
    })
    assert invalid_window.status_code == 422

    disabled = create_system(client, account['id'], name='Disabled System', domain='disabled.example', status='DISABLED')
    rejected = client.post('/api/v1/policies', json={'system_id': disabled['id'], 'name': 'Disabled Policy', 'storage_budget_bytes': 1})
    assert rejected.status_code == 409
    assert rejected.json()['error']['code'] == 'system_disabled'


def test_07_input_hardening_rejects_injection_and_paths(client):
    injection = client.get('/api/v1/hosting-accounts', params={'search': "' OR 1=1 --"})
    assert injection.status_code == 200
    assert injection.json()['total'] == 0
    control = client.get('/api/v1/hosting-accounts', params={'search': 'bad\x00term'})
    assert control.status_code == 422
    assert control.json()['error']['code'] == 'invalid_search'

    bad_sort = client.get('/api/v1/systems', params={'sort': 'name; DROP TABLE systems'})
    assert bad_sort.status_code == 422
    unknown_sort = client.get('/api/v1/systems', params={'sort': 'password'})
    assert unknown_sort.status_code == 422
    assert unknown_sort.json()['error']['code'] == 'invalid_sort'

    bad_destination = client.post('/api/v1/restorations', json={
        'backup_artifact_id': str(uuid.uuid4()), 'authorized_destination': '../escape',
    })
    assert bad_destination.status_code == 422
    absolute_destination = client.post('/api/v1/restorations', json={
        'backup_artifact_id': str(uuid.uuid4()), 'authorized_destination': '/etc/restore',
    })
    assert absolute_destination.status_code == 422


def test_08_error_envelope_and_unknown_routes(client):
    missing = client.get(f'/api/v1/hosting-accounts/{uuid.uuid4()}')
    assert missing.status_code == 404
    assert missing.json()['error']['code'] == 'not_found'
    assert missing.json()['request_id'] == missing.headers['x-request-id']

    invalid_id = client.get('/api/v1/hosting-accounts/not-a-uuid')
    assert invalid_id.status_code == 422
    assert invalid_id.json()['error']['code'] == 'validation_error'
    assert invalid_id.json()['error']['details']
    assert 'input' not in str(invalid_id.json()['error']['details'])

    unknown = client.get('/api/v1/does-not-exist')
    assert unknown.status_code == 404
    assert unknown.json()['error']['code'] == 'not_found'


def test_09_pagination_search_and_limits(seeded_client):
    first = seeded_client.get('/api/v1/systems', params={'page': 1, 'page_size': 2, 'sort': 'name', 'order': 'asc'})
    assert first.status_code == 200
    body = first.json()
    assert body['total'] == 5
    assert body['pages'] == 3
    assert len(body['items']) == 2
    second = seeded_client.get('/api/v1/systems', params={'page': 2, 'page_size': 2, 'sort': 'name', 'order': 'asc'})
    assert {item['id'] for item in body['items']}.isdisjoint({item['id'] for item in second.json()['items']})

    search = seeded_client.get('/api/v1/systems', params={'search': 'Sede Demo'})
    assert search.status_code == 200
    assert search.json()['total'] == 1
    too_large = seeded_client.get('/api/v1/systems', params={'page_size': 101})
    assert too_large.status_code == 422
    invalid_order = seeded_client.get('/api/v1/systems', params={'order': 'sideways'})
    assert invalid_order.status_code == 422


def test_10_read_only_catalogs_and_storage(seeded_client):
    agents = seeded_client.get('/api/v1/agents')
    backups = seeded_client.get('/api/v1/backups')
    storage = seeded_client.get('/api/v1/storage')
    alerts = seeded_client.get('/api/v1/alerts')
    assert agents.json()['total'] == 3
    assert backups.json()['total'] == 4
    assert storage.json()['total'] == 2
    assert alerts.json()['total'] == 3
    assert all('credentials_reference' not in item for item in seeded_client.get('/api/v1/hosting-accounts').json()['items'])
    assert seeded_client.get('/api/v1/backups', params={'verification_status': 'VERIFIED'}).json()['total'] == 3
    assert seeded_client.get('/api/v1/agents', params={'status': 'ONLINE'}).json()['total'] == 2
    assert seeded_client.get('/api/v1/storage', params={'is_primary': 'true'}).json()['total'] == 1
    assert seeded_client.post('/api/v1/agents', json={}).status_code == 405
