"""Phase 7.2 integration checks for the local administrative API.

These tests use the existing in-process TestClient and isolated temporary
SQLite databases. They do not contact external services or enable real
operations.
"""
import uuid

from fastapi.testclient import TestClient

from backend.app.services.demo import seed_demo
from backend.tests.auth_helpers import (
    TEST_ADMIN_PASSWORD,
    TEST_ADMIN_USERNAME,
    ensure_admin,
    login,
)
from backend.tests.factories import (
    account_payload,
    create_account,
    create_job,
    create_policy,
    create_system,
)

CHANGED_ADMIN_PASSWORD = 'Phase72Changed!2026Unique'


def _error(response, status_code, code):
    assert response.status_code == status_code, response.text
    body = response.json()
    assert body['error']['code'] == code, body
    assert body['request_id'], body
    return body


def test_p72_auth_session_csrf_and_password_change(application):
    ensure_admin(application)

    with TestClient(application) as client:
        login(client)
        csrf_token = client.headers['X-CSRF-Token']
        assert client.get('/api/v1/auth/me').json()['user']['username'] == TEST_ADMIN_USERNAME

        del client.headers['X-CSRF-Token']
        _error(
            client.post('/api/v1/hosting-accounts', json=account_payload(name='CSRF rejected account')),
            403,
            'csrf_validation_failed',
        )
        client.headers['X-CSRF-Token'] = csrf_token

        changed = client.post(
            '/api/v1/auth/change-password',
            json={'current_password': TEST_ADMIN_PASSWORD, 'new_password': CHANGED_ADMIN_PASSWORD},
        )
        assert changed.status_code == 204, changed.text
        assert client.get('/api/v1/auth/me').status_code == 401

    with TestClient(application) as client:
        login(client, password=CHANGED_ADMIN_PASSWORD)
        assert client.get('/api/v1/auth/me').json()['user']['username'] == TEST_ADMIN_USERNAME
        assert client.post('/api/v1/auth/logout').status_code == 204
        assert client.get('/api/v1/auth/me').status_code == 401


def test_p72_admin_flow_persists_in_sqlite_and_audit(application):
    ensure_admin(application)
    with application.state.session_factory() as session:
        assert seed_demo(session)['seeded'] is True

    with TestClient(application) as client:
        login(client)
        audit_before = client.get('/api/v1/audit-events', params={'page_size': 100}).json()['total']

        account = create_account(
            client,
            name='Fase 72 Demo Hosting',
            provider='DemoCloud',
            host='phase72-hosting.example',
            credentials_reference='secret-ref://demo/phase72-hosting',
        )
        system = create_system(
            client,
            account['id'],
            name='Fase 72 Demo Site',
            domain='phase72.example',
            authorized_directories=['public_html'],
            database_references=['phase72_db'],
        )
        policy = create_policy(client, system['id'], name='Fase 72 Daily Policy')
        job = create_job(client, system['id'], policy_id=policy['id'])

        simulated_job = client.post(f"/api/v1/jobs/{job['id']}/simulate", json={'scenario': 'success'})
        assert simulated_job.status_code == 200, simulated_job.text
        assert simulated_job.json()['simulated'] is True
        assert simulated_job.json()['mode'] == 'SIMULATED'
        assert simulated_job.json()['job']['execution_mode'] == 'SIMULATED'

        alert = client.post(
            '/api/v1/alerts',
            json={
                'system_id': system['id'],
                'severity': 'MEDIUM',
                'category': 'integration',
                'title': 'Fase 72 alerta local',
                'message': 'Alerta ficticia creada por la validación de integración.',
            },
        )
        assert alert.status_code == 201, alert.text
        alert_id = alert.json()['id']
        acknowledged = client.patch(f'/api/v1/alerts/{alert_id}', json={'action': 'ACKNOWLEDGE'})
        assert acknowledged.status_code == 200, acknowledged.text
        assert acknowledged.json()['status'] == 'ACKNOWLEDGED'
        resolved = client.patch(
            f'/api/v1/alerts/{alert_id}',
            json={'action': 'RESOLVE', 'evidence': 'Comprobación ficticia en SQLite local.'},
        )
        assert resolved.status_code == 200, resolved.text
        assert resolved.json()['status'] == 'RESOLVED'

        artifacts = client.get(
            '/api/v1/backups',
            params={'page_size': 100, 'verification_status': 'VERIFIED'},
        ).json()['items']
        artifact = artifacts[0]
        restore = client.post(
            '/api/v1/restorations',
            json={
                'backup_artifact_id': artifact['id'],
                'authorized_destination': 'restore/phase72-demo',
                'execution_mode': 'SIMULATED',
            },
        )
        assert restore.status_code == 201, restore.text
        assert restore.json()['status'] == 'REQUESTED'
        simulated_restore = client.post(
            f"/api/v1/restorations/{restore.json()['id']}/simulate",
            json={'scenario': 'success'},
        )
        assert simulated_restore.status_code == 200, simulated_restore.text
        assert simulated_restore.json()['simulated'] is True
        assert simulated_restore.json()['request']['status'] == 'COMPLETED'

        approval = client.post(
            '/api/v1/approvals',
            json={
                'operation': 'NEUBOX_CONNECT',
                'resource_type': 'hosting_account',
                'resource_id': account['id'],
                'reason': 'Solicitud ficticia de integración local.',
            },
        )
        assert approval.status_code == 201, approval.text
        approval_id = approval.json()['id']
        assert approval.json()['execution_allowed'] is False
        self_approval = client.post(
            f'/api/v1/approvals/{approval_id}/decision',
            json={'decision': 'APPROVE', 'reason': 'Intento local de autoaprobación.'},
        )
        _error(self_approval, 403, 'self_approval_forbidden')

        audit_after = client.get('/api/v1/audit-events', params={'page_size': 100}).json()['total']
        assert audit_after > audit_before
        actor_audit = client.get(
            '/api/v1/audit-events',
            params={'page_size': 100, 'actor': TEST_ADMIN_USERNAME},
        )
        assert actor_audit.status_code == 200, actor_audit.text
        assert actor_audit.json()['total'] > 0
        assert any(item['action'] == 'hosting_account.create' for item in actor_audit.json()['items'])

    with TestClient(application) as reopened:
        login(reopened)
        assert reopened.get(f"/api/v1/hosting-accounts/{account['id']}").json()['name'] == 'Fase 72 Demo Hosting'
        assert reopened.get(f"/api/v1/systems/{system['id']}").status_code == 200
        assert reopened.get(f"/api/v1/policies/{policy['id']}").status_code == 200
        assert reopened.get(f"/api/v1/jobs/{job['id']}").status_code == 200
        assert reopened.get(f'/api/v1/alerts/{alert_id}').status_code == 200
        assert reopened.get(f"/api/v1/restorations/{restore.json()['id']}").status_code == 200


def test_p72_duplicate_and_validation_error_envelopes(seeded_client):
    systems = seeded_client.get('/api/v1/systems', params={'page_size': 100}).json()['items']
    system = systems[0]
    schedule_name = f"Fase 72 Schedule {uuid.uuid4().hex[:8]}"
    schedule_payload = {
        'system_id': system['id'],
        'name': schedule_name,
        'kind': 'DAILY',
        'timezone': 'UTC',
        'local_time': '02:30',
        'task_type': 'BACKUP_FULL',
        'priority': 50,
        'enabled': True,
    }
    created = seeded_client.post('/api/v1/schedules', json=schedule_payload)
    assert created.status_code == 201, created.text

    duplicate = seeded_client.post('/api/v1/schedules', json=schedule_payload)
    _error(duplicate, 409, 'duplicate_schedule_name')

    missing = seeded_client.get(f'/api/v1/systems/{uuid.uuid4()}')
    _error(missing, 404, 'not_found')

    invalid = seeded_client.post('/api/v1/hosting-accounts', json={'name': 'Solo nombre'})
    _error(invalid, 422, 'validation_error')

    duplicate_account = seeded_client.post(
        '/api/v1/hosting-accounts',
        json=account_payload(name='Sede Demo Hosting', host='duplicate.example'),
    )
    _error(duplicate_account, 409, 'duplicate_hosting_account')


def test_p72_rbac_is_enforced_by_backend(client, viewer_client, auditor_client, operator_client):
    assert client.get('/api/v1/users').status_code == 200
    assert client.get('/api/v1/roles').status_code == 200
    assert client.get('/api/v1/audit-events').status_code == 200

    assert viewer_client.get('/api/v1/dashboard/summary').status_code == 200
    assert viewer_client.get('/api/v1/systems').status_code == 200
    _error(viewer_client.get('/api/v1/users'), 403, 'forbidden')
    _error(viewer_client.get('/api/v1/audit-events'), 403, 'forbidden')
    _error(viewer_client.post('/api/v1/systems', json={}), 403, 'forbidden')

    assert auditor_client.get('/api/v1/users').status_code == 200
    assert auditor_client.get('/api/v1/audit-events').status_code == 200
    _error(auditor_client.post('/api/v1/systems', json={}), 403, 'forbidden')
    _error(auditor_client.post('/api/v1/users', json={}), 403, 'forbidden')

    assert operator_client.get('/api/v1/automation/summary').status_code == 200
    _error(operator_client.get('/api/v1/users'), 403, 'forbidden')
    _error(operator_client.get('/api/v1/audit-events'), 403, 'forbidden')


def test_p72_real_operations_remain_blocked(seeded_client):
    systems = seeded_client.get('/api/v1/systems', params={'page_size': 100}).json()['items']
    system = systems[0]
    real_job = seeded_client.post(
        '/api/v1/jobs',
        json={'system_id': system['id'], 'job_type': 'FULL', 'execution_mode': 'REAL'},
    )
    _error(real_job, 403, 'real_operations_disabled')

    artifacts = seeded_client.get('/api/v1/backups', params={'page_size': 100}).json()['items']
    real_restore = seeded_client.post(
        '/api/v1/restorations',
        json={
            'backup_artifact_id': artifacts[0]['id'],
            'authorized_destination': 'restore/phase72-real-attempt',
            'execution_mode': 'REAL',
        },
    )
    _error(real_restore, 403, 'real_operations_disabled')

    real_storage = seeded_client.post(
        '/api/v1/storage',
        json={
            'name': 'Fase 72 Real Storage',
            'storage_type': 'LOCAL',
            'root_alias': 'primary',
            'location_reference': 'phase72/real-storage',
            'operation_mode': 'REAL',
        },
    )
    _error(real_storage, 403, 'real_operations_disabled')

    health = seeded_client.get('/health').json()
    assert health['real_operations_enabled'] is False
    assert health['simulated_only'] is True
