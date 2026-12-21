"""Phase 7 authentication, RBAC, sessions, approvals, audit and migrations."""
import uuid
from datetime import timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session

from backend.app.core.time import utcnow
from backend.app.db.session import create_engine_for
from backend.app.models.entities import (
    ApprovalRequest,
    AuditEvent,
    AuthAttempt,
    HostingAccount,
    User,
)
from backend.app.models.enums import AccountStatus, ConnectionProtocol, UserStatus
from backend.app.schemas.security import UserCreate
from backend.app.services import security as security_service
from backend.tests.auth_helpers import (
    TEST_ADMIN_PASSWORD,
    TEST_ADMIN_USERNAME,
    ensure_admin,
    login,
)
from backend.tests.factories import account_payload

ROOT = Path(__file__).resolve().parents[2]
PHASE6 = '6a1f2c3d4e5f'
NEW_PASSWORD = 'HandlerChanged!2026Unique'
RESET_PASSWORD = 'ResetByAdmin!2026Unique'
FINAL_PASSWORD = 'FinalChanged!2026Unique'


def _csrf(client):
    response = client.get('/api/v1/auth/csrf')
    assert response.status_code == 200
    client.headers['X-CSRF-Token'] = response.json()['csrf_token']
    return response.json()['csrf_token']


def test_p7_01_public_surface_openapi_security_and_cors(application, client):
    with TestClient(application) as anonymous:
        assert anonymous.get('/health').status_code == 200
        assert anonymous.get('/api/v1/auth/csrf').status_code == 200
        assert anonymous.get('/openapi.json').status_code == 401
        assert anonymous.get('/api/v1/systems').status_code == 401
        preflight = anonymous.options(
            '/api/v1/systems',
            headers={
                'Origin': 'http://localhost:5173',
                'Access-Control-Request-Method': 'GET',
                'Access-Control-Request-Headers': 'X-CSRF-Token',
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers['access-control-allow-origin'] == 'http://localhost:5173'
        assert preflight.headers['access-control-allow-credentials'] == 'true'

    schema = client.get('/openapi.json').json()
    public = {('/health', 'get'), ('/api/v1/auth/csrf', 'get'), ('/api/v1/auth/login', 'post')}
    for path, item in schema['paths'].items():
        if not path.startswith('/api/v1/'):
            continue
        for method, operation in item.items():
            if method not in {'get', 'post', 'put', 'patch', 'delete'}:
                continue
            if (path, method) in public:
                assert 'security' not in operation
            else:
                assert 'security' in operation, f'{method.upper()} {path}'
    assert not any('execute' in path for path in schema['paths'])


def test_p7_02_login_cookies_headers_and_generic_failures(application, db_session):
    ensure_admin(application)
    with TestClient(application) as client:
        without_csrf = client.post('/api/v1/auth/login', json={'username': TEST_ADMIN_USERNAME, 'password': TEST_ADMIN_PASSWORD})
        assert without_csrf.status_code == 403
        assert without_csrf.json()['error']['code'] == 'csrf_validation_failed'

        _csrf(client)
        bad_password = client.post('/api/v1/auth/login', json={'username': TEST_ADMIN_USERNAME, 'password': 'WrongPassword!123'})
        unknown_user = client.post('/api/v1/auth/login', json={'username': 'no-such-user', 'password': 'WrongPassword!123'})
        assert bad_password.status_code == unknown_user.status_code == 401
        assert bad_password.json()['error'] == unknown_user.json()['error']
        assert bad_password.json()['error']['code'] == 'invalid_credentials'

        success = client.post('/api/v1/auth/login', json={'username': TEST_ADMIN_USERNAME, 'password': TEST_ADMIN_PASSWORD})
        assert success.status_code == 200
        cookies = success.headers.get_list('set-cookie')
        session_cookie = next(item for item in cookies if item.startswith('sentinel_session='))
        csrf_cookie = next(item for item in cookies if item.startswith('sentinel_csrf='))
        assert 'HttpOnly' in session_cookie
        assert 'samesite=lax' in session_cookie.lower()
        assert 'HttpOnly' not in csrf_cookie
        token = success.cookies.get('sentinel_session')
        assert token and token not in success.text
        assert success.json()['user']['username'] == TEST_ADMIN_USERNAME
        assert 'password_hash' not in success.text

    event = db_session.scalar(select(AuditEvent).where(AuditEvent.action == 'auth.login'))
    assert event is not None and event.actor_user_id is not None
    assert 'WrongPassword' not in str(event.details)


def test_p7_03_lockout_is_temporary_and_rate_limited(application, db_session):
    ensure_admin(application)
    username = 'locked-phase7-user'
    security_service.create_user(
        db_session,
        UserCreate(
            name='Lockout Target', username=username, email=None,
            password='LockoutTarget!2026Unique', roles=['VIEWER'], must_change_password=False,
        ),
    )
    with TestClient(application) as client:
        _csrf(client)
        for _ in range(5):
            response = client.post('/api/v1/auth/login', json={'username': username, 'password': 'WrongPassword!123'})
            assert response.status_code == 401
        limited = client.post('/api/v1/auth/login', json={'username': username, 'password': 'WrongPassword!123'})
        assert limited.status_code == 429
        assert limited.json()['error']['code'] == 'too_many_login_attempts'

        user = db_session.scalar(select(User).where(User.username == username))
        db_session.refresh(user)
        assert user.status == UserStatus.LOCKED
        attempts = db_session.scalars(select(AuthAttempt).where(AuthAttempt.username == username)).all()
        assert len(attempts) >= 6
        for attempt in attempts:
            attempt.attempted_at = utcnow() - timedelta(hours=1)
        user.locked_until = utcnow() - timedelta(seconds=1)
        db_session.commit()

        recovered = client.post('/api/v1/auth/login', json={'username': username, 'password': 'LockoutTarget!2026Unique'})
        assert recovered.status_code == 200, recovered.text


def test_p7_04_csrf_and_origin_are_enforced(client):
    original = client.headers['X-CSRF-Token']
    del client.headers['X-CSRF-Token']
    missing = client.post('/api/v1/hosting-accounts', json=account_payload())
    assert missing.status_code == 403
    assert missing.json()['error']['code'] == 'csrf_validation_failed'

    client.headers['X-CSRF-Token'] = 'not-the-cookie-token'
    wrong = client.post('/api/v1/hosting-accounts', json=account_payload())
    assert wrong.status_code == 403
    assert wrong.json()['error']['code'] == 'csrf_validation_failed'

    client.headers['X-CSRF-Token'] = original
    evil_origin = client.post(
        '/api/v1/hosting-accounts',
        json=account_payload(),
        headers={'Origin': 'https://evil.example'},
    )
    assert evil_origin.status_code == 403
    assert evil_origin.json()['error']['code'] == 'origin_not_allowed'

    allowed = client.post(
        '/api/v1/hosting-accounts',
        json=account_payload(),
        headers={'Origin': 'http://localhost:5173'},
    )
    assert allowed.status_code == 201, allowed.text


def test_p7_05_session_listing_revocation_and_logout(application, client):
    with TestClient(application) as other:
        login(other)
        other_me = other.get('/api/v1/auth/me')
        assert other_me.status_code == 200
        other_session = other_me.json()['session_id']
        own = client.get('/api/v1/auth/me').json()
        listing = client.get('/api/v1/security/sessions')
        assert listing.status_code == 200
        items = listing.json()['items']
        assert any(item['id'] == other_session and item['username'] == TEST_ADMIN_USERNAME for item in items)
        assert any(item['id'] == own['session_id'] and item['current'] is True for item in items)
        revoked = client.delete(f'/api/v1/security/sessions/{other_session}')
        assert revoked.status_code == 204
        assert other.get('/api/v1/auth/me').status_code == 401

    assert client.post('/api/v1/auth/logout').status_code == 204
    assert client.get('/api/v1/auth/me').status_code == 401


def test_p7_06_password_change_revokes_sessions(operator_client):
    changed = operator_client.post(
        '/api/v1/auth/change-password',
        json={'current_password': TEST_ADMIN_PASSWORD, 'new_password': NEW_PASSWORD},
    )
    assert changed.status_code == 204, changed.text
    assert operator_client.get('/api/v1/auth/me').status_code == 401
    _csrf(operator_client)
    old_login = operator_client.post('/api/v1/auth/login', json={'username': 'pytest-operator', 'password': TEST_ADMIN_PASSWORD})
    assert old_login.status_code == 401
    session = login(operator_client, 'pytest-operator', NEW_PASSWORD)
    assert session['user']['must_change_password'] is False


def test_p7_07_user_management_rbac_and_argon2id(application, client, db_session):
    created = client.post('/api/v1/users', json={
        'name': 'Phase Seven Viewer',
        'username': 'phase7-viewer',
        'email': 'viewer@example.invalid',
        'password': 'PhaseSevenViewer!2026',
        'roles': ['VIEWER'],
        'must_change_password': False,
    })
    assert created.status_code == 201, created.text
    body = created.json()
    assert body['roles'] == ['VIEWER']
    assert 'password_hash' not in created.text and 'argon2' not in created.text
    stored = db_session.get(User, uuid.UUID(body['id']))
    assert stored.password_hash.startswith('$argon2id$')

    listing = client.get('/api/v1/users', params={'search': 'phase7-viewer'})
    assert listing.status_code == 200 and listing.json()['total'] == 1
    assert 'argon2' not in listing.text

    duplicate = client.post('/api/v1/users', json={
        'name': 'Duplicate', 'username': 'phase7-viewer',
        'password': 'DuplicateUser!2026Unique', 'roles': ['VIEWER'],
    })
    assert duplicate.status_code == 409
    assert duplicate.json()['error']['code'] == 'duplicate_username'

    invalid_role = client.post('/api/v1/users', json={
        'name': 'Invalid Role', 'username': 'phase7-invalid',
        'password': 'InvalidRole!2026Unique', 'roles': ['SUPERUSER'],
    })
    assert invalid_role.status_code == 422
    assert invalid_role.json()['error']['code'] == 'invalid_role'

    with TestClient(application) as viewer:
        login(viewer, 'phase7-viewer', 'PhaseSevenViewer!2026')
        assert viewer.get('/api/v1/systems').status_code == 200
        denied_write = viewer.post('/api/v1/hosting-accounts', json=account_payload())
        assert denied_write.status_code == 403
        assert denied_write.json()['error']['code'] == 'forbidden'
        assert viewer.get('/api/v1/audit-events').status_code == 403


def test_p7_08_self_elevation_and_self_disable_are_forbidden(client):
    current = client.get('/api/v1/auth/me').json()
    user_id = current['user']['id']
    role_change = client.patch(f'/api/v1/users/{user_id}', json={'roles': ['OPERATOR']})
    assert role_change.status_code == 409
    assert role_change.json()['error']['code'] == 'self_role_change_forbidden'
    disable = client.patch(f'/api/v1/users/{user_id}', json={'status': 'DISABLED'})
    assert disable.status_code == 409
    assert disable.json()['error']['code'] == 'self_disable_forbidden'


def test_p7_09_disable_revokes_existing_sessions(application, client):
    created = client.post('/api/v1/users', json={
        'name': 'Disable Target', 'username': 'phase7-disable',
        'password': 'DisableTarget!2026Unique', 'roles': ['VIEWER'],
        'must_change_password': False,
    })
    assert created.status_code == 201
    with TestClient(application) as target:
        login(target, 'phase7-disable', 'DisableTarget!2026Unique')
        disabled = client.patch(f"/api/v1/users/{created.json()['id']}", json={'status': 'DISABLED'})
        assert disabled.status_code == 200
        assert target.get('/api/v1/auth/me').status_code == 401
        assert target.post('/api/v1/auth/login', json={
            'username': 'phase7-disable', 'password': 'DisableTarget!2026Unique',
        }).status_code == 401


def test_p7_10_admin_reset_forces_password_change(application, client):
    created = client.post('/api/v1/users', json={
        'name': 'Reset Target', 'username': 'phase7-reset',
        'password': 'ResetTarget!2026Unique', 'roles': ['VIEWER'],
        'must_change_password': False,
    })
    user_id = created.json()['id']
    with TestClient(application) as target:
        login(target, 'phase7-reset', 'ResetTarget!2026Unique')
        reset = client.post(f'/api/v1/users/{user_id}/reset-password', json={
            'new_password': RESET_PASSWORD, 'reason': 'Routine test reset',
        })
        assert reset.status_code == 204
        assert target.get('/api/v1/auth/me').status_code == 401
        assert target.post('/api/v1/auth/login', json={
            'username': 'phase7-reset', 'password': 'ResetTarget!2026Unique',
        }).status_code == 401
        session = login(target, 'phase7-reset', RESET_PASSWORD)
        assert session['user']['must_change_password'] is True
        blocked = target.get('/api/v1/systems')
        assert blocked.status_code == 403
        assert blocked.json()['error']['code'] == 'password_change_required'
        changed = target.post('/api/v1/auth/change-password', json={
            'current_password': RESET_PASSWORD, 'new_password': FINAL_PASSWORD,
        })
        assert changed.status_code == 204, changed.text
    with TestClient(application) as final:
        final_session = login(final, 'phase7-reset', FINAL_PASSWORD)
        assert final_session['user']['must_change_password'] is False
        assert final.get('/api/v1/systems').status_code == 200


def test_p7_11_approval_workflow_never_executes(application, client, db_session):
    created = client.post('/api/v1/users', json={
        'name': 'Phase Seven Operator', 'username': 'phase7-operator',
        'password': 'PhaseSevenOperator!2026', 'roles': ['OPERATOR'],
        'must_change_password': False,
    })
    assert created.status_code == 201
    with TestClient(application) as operator:
        login(operator, 'phase7-operator', 'PhaseSevenOperator!2026')
        approval = operator.post('/api/v1/approvals', json={
            'operation': 'RESTORE_REAL',
            'resource_type': 'restore_request',
            'resource_id': 'demo-restore-1',
            'reason': 'Verify sensitive restore workflow',
            'ttl_hours': 4,
        })
        assert approval.status_code == 201, approval.text
        approval_id = approval.json()['id']
        assert approval.json()['status'] == 'PENDING'
        assert approval.json()['execution_allowed'] is False

        self_decision = operator.post(f'/api/v1/approvals/{approval_id}/decision', json={
            'decision': 'APPROVE', 'reason': 'Attempting self approval',
        })
        assert self_decision.status_code == 403
        assert self_decision.json()['error']['code'] == 'self_approval_forbidden'

        decided = client.post(f'/api/v1/approvals/{approval_id}/decision', json={
            'decision': 'APPROVE', 'reason': 'Approved for workflow validation only',
        })
        assert decided.status_code == 200, decided.text
        assert decided.json()['status'] == 'APPROVED'
        assert decided.json()['execution_allowed'] is False
        assert decided.json()['blocked_reason'] == 'effective_simulation_only'

        second = client.post('/api/v1/approvals', json={
            'operation': 'DELETE_BACKUP', 'resource_type': 'backup_artifact',
            'reason': 'Validate rejection workflow', 'ttl_hours': 1,
        })
        assert second.status_code == 201
        rejected = operator.post(f"/api/v1/approvals/{second.json()['id']}/decision", json={
            'decision': 'REJECT', 'reason': 'Rejected during workflow validation',
        })
        assert rejected.status_code == 200
        assert rejected.json()['status'] == 'REJECTED'

        expired = client.post('/api/v1/approvals', json={
            'operation': 'REMOTE_CLEANUP', 'resource_type': 'storage_location',
            'reason': 'Expired approval validation', 'ttl_hours': 1,
        })
        record = db_session.get(ApprovalRequest, uuid.UUID(expired.json()['id']))
        record.expires_at = utcnow() - timedelta(minutes=1)
        db_session.commit()
        expired_decision = operator.post(f"/api/v1/approvals/{record.id}/decision", json={
            'decision': 'APPROVE', 'reason': 'Too late for this approval',
        })
        assert expired_decision.status_code == 409
        assert expired_decision.json()['error']['code'] == 'approval_expired'

    invalid = client.post('/api/v1/approvals', json={
        'operation': 'RESTORE_REAL', 'resource_type': 'restore_request', 'reason': 'bad',
    })
    assert invalid.status_code == 422
    assert invalid.json()['error']['code'] == 'validation_error'


def test_p7_12_audit_security_events_and_catalog(application, client):
    with TestClient(application) as anonymous:
        _csrf(anonymous)
        anonymous.post('/api/v1/auth/login', json={'username': 'unknown-audit-user', 'password': 'WrongPassword!123'})
        anonymous.post('/api/v1/auth/login', json={'username': TEST_ADMIN_USERNAME, 'password': TEST_ADMIN_PASSWORD})

    attempts = client.get('/api/v1/security/events', params={'limit': 50})
    assert attempts.status_code == 200
    actions = {item['action'] for item in attempts.json()}
    assert 'auth.login_failed' in actions and 'auth.login_succeeded' in actions
    assert 'WrongPassword' not in attempts.text
    assert 'argon2' not in attempts.text

    audit = client.get('/api/v1/audit-events', params={'action': 'auth.login'})
    assert audit.status_code == 200 and audit.json()['total'] >= 1
    assert audit.json()['items'][0]['actor_user_id']
    assert 'argon2' not in audit.text

    summary = client.get('/api/v1/security/summary')
    assert summary.status_code == 200
    assert summary.json()['simulation_only'] is True
    assert summary.json()['real_operations_enabled'] is False
    assert summary.json()['users_total'] >= 1

    roles = client.get('/api/v1/roles')
    assert roles.status_code == 200
    admin = next(item for item in roles.json() if item['name'] == 'ADMIN')
    assert admin['is_system'] is True and admin['permissions']
    permissions = client.get('/api/v1/permissions')
    assert permissions.status_code == 200 and len(permissions.json()) >= 30

    schema = client.get('/openapi.json').json()
    assert list(schema['paths']['/api/v1/audit-events']) == ['get']


def test_p7_13_migration_adds_security_without_default_users(tmp_path, monkeypatch):
    database = tmp_path / 'phase7-migration.sqlite3'
    url = f'sqlite+pysqlite:///{database}'
    monkeypatch.setenv('SENTINEL_ADMIN_DATABASE_URL', url)
    config = Config(str(ROOT / 'backend' / 'alembic.ini'))
    config.set_main_option('script_location', str(ROOT / 'backend' / 'migrations'))

    command.upgrade(config, PHASE6)
    engine = create_engine_for(url)
    with Session(engine) as session:
        account = HostingAccount(
            name='Phase Six Preserved', provider='TEST', host='preserved.invalid',
            connection_protocol=ConnectionProtocol.SFTP,
            credentials_reference='secret-ref://test/phase7',
            status=AccountStatus.UNVERIFIED,
        )
        session.add(account)
        session.commit()

    command.upgrade(config, 'head')
    command.check(config)
    tables = set(inspect(engine).get_table_names())
    assert {'users', 'roles', 'permissions', 'user_roles', 'role_permissions', 'auth_sessions', 'auth_attempts', 'approval_requests'} <= tables
    with engine.connect() as connection:
        assert connection.execute(text('SELECT COUNT(*) FROM users')).scalar_one() == 0
        assert connection.execute(text('SELECT name FROM hosting_accounts')).scalar_one() == 'Phase Six Preserved'

    command.downgrade(config, PHASE6)
    remaining = set(inspect(engine).get_table_names())
    assert 'users' not in remaining and 'auth_sessions' not in remaining
    with engine.connect() as connection:
        assert connection.execute(text('SELECT name FROM hosting_accounts')).scalar_one() == 'Phase Six Preserved'
    command.upgrade(config, 'head')
    engine.dispose()


def test_p7_14_demo_seed_creates_no_security_accounts(seeded_session):
    assert seeded_session.scalar(select(func.count(User.id))) == 0
