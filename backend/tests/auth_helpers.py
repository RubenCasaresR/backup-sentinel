"""Test-only authentication bootstrap and login helpers."""
from sqlalchemy import select

from backend.app.models.entities import User
from backend.app.models.enums import UserStatus
from backend.app.security.passwords import hash_password
from backend.app.services import security as security_service

TEST_ADMIN_USERNAME = 'pytest-admin'
TEST_ADMIN_PASSWORD = 'PytestAdmin!Correct9Horse'
TEST_ADMIN_HASH = hash_password(TEST_ADMIN_PASSWORD)


def ensure_admin(application, username=TEST_ADMIN_USERNAME, roles=('ADMIN',), password=TEST_ADMIN_PASSWORD):
    with application.state.session_factory() as session:
        security_service.ensure_rbac(session)
        user = session.scalar(select(User).where(User.username == username))
        if user is None:
            user = User(
                name='Pytest Administrator',
                username=username,
                email=None,
                password_hash=TEST_ADMIN_HASH if password == TEST_ADMIN_PASSWORD else hash_password(password),
                status=UserStatus.ACTIVE,
                security_version=1,
                must_change_password=False,
            )
            session.add(user)
            session.flush()
            security_service.set_user_roles(session, user, roles)
            session.commit()
        return username, password


def login(client, username=TEST_ADMIN_USERNAME, password=TEST_ADMIN_PASSWORD):
    csrf = client.get('/api/v1/auth/csrf')
    assert csrf.status_code == 200, csrf.text
    client.headers['X-CSRF-Token'] = csrf.json()['csrf_token']
    response = client.post('/api/v1/auth/login', json={'username': username, 'password': password})
    assert response.status_code == 200, response.text
    client.headers['X-CSRF-Token'] = response.json()['csrf_token']
    return response.json()


def authenticate_client(client, application, roles=('ADMIN',), username=TEST_ADMIN_USERNAME):
    username, password = ensure_admin(application, username=username, roles=roles)
    return login(client, username, password)
