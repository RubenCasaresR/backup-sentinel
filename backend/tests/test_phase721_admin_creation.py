"""Phase 7.2.1 checks for the interactive initial-administrator flow."""
import builtins
import os
import pty
import select as select_module
import signal
import sqlite3
import subprocess
import time
from pathlib import Path

import pytest
from sqlalchemy import func, select

from backend.app import cli
from backend.app.db.session import create_engine_for, create_session_factory
from backend.app.models.entities import Role, User, UserRole
from backend.app.models.enums import UserStatus
from backend.app.services.security import active_admin_count

ROOT = Path(__file__).resolve().parents[2]
ADMIN_PASSWORD = 'Phase721Admin!Cobalt9'
ADMIN_USERNAME = 'phase721.admin'


def _set_cli_environment(monkeypatch, database, storage):
    monkeypatch.setenv('SENTINEL_ENV', 'test')
    monkeypatch.setenv('SENTINEL_ADMIN_DATABASE_URL', f'sqlite+pysqlite:///{database}')
    monkeypatch.setenv('SENTINEL_STORAGE_ROOTS', f'primary={storage};secondary={storage}')
    monkeypatch.setenv('SENTINEL_AUTH_MODE', 'enabled')
    monkeypatch.setenv('SENTINEL_LOCAL_ONLY', '1')
    monkeypatch.setenv('SENTINEL_SECURE_COOKIES', '0')


@pytest.fixture()
def cli_database(tmp_path, monkeypatch):
    database = tmp_path / 'admin.sqlite3'
    storage = tmp_path / 'storage'
    storage.mkdir()
    _set_cli_environment(monkeypatch, database, storage)
    assert cli.main(['init']) == 0
    return database


def _run_create(monkeypatch, capsys, answers, passwords):
    answers_iter = iter(answers)
    passwords_iter = iter(passwords)
    monkeypatch.setattr(builtins, 'input', lambda prompt='': next(answers_iter))
    monkeypatch.setattr(cli.getpass, 'getpass', lambda prompt='': next(passwords_iter))
    capsys.readouterr()
    code = cli.main(['create-admin'])
    return code, capsys.readouterr().out


def _snapshot(database):
    engine = create_engine_for(f'sqlite+pysqlite:///{database}')
    factory = create_session_factory(engine)
    try:
        with factory() as session:
            users = session.scalars(select(User).order_by(User.username)).all()
            user_rows = []
            for user in users:
                role_names = session.scalars(
                    select(Role.name)
                    .join(UserRole, UserRole.role_id == Role.id)
                    .where(UserRole.user_id == user.id)
                    .order_by(Role.name)
                ).all()
                user_rows.append(
                    {
                        'username': user.username,
                        'name': user.name,
                        'email': user.email,
                        'status': user.status,
                        'roles': list(role_names),
                        'must_change_password': user.must_change_password,
                        'password_hash': user.password_hash,
                    }
                )
            admin_count = session.scalar(
                select(func.count(func.distinct(User.id)))
                .join(UserRole, UserRole.user_id == User.id)
                .join(Role, Role.id == UserRole.role_id)
                .where(Role.name == 'ADMIN')
            )
            return {
                'users': user_rows,
                'admin_count': admin_count or 0,
                'active_admin_count': active_admin_count(session),
            }
    finally:
        engine.dispose()


def test_p721_cli_creates_admin_with_empty_email_and_persists(cli_database, monkeypatch, capsys):
    code, output = _run_create(
        monkeypatch,
        capsys,
        ['  Phase721.Admin  ', '  Fase 7.2.1 Admin  ', ''],
        [ADMIN_PASSWORD, ADMIN_PASSWORD],
    )

    assert code == 0
    assert "'created': 'phase721.admin'" in output
    assert "'roles': ['ADMIN']" in output
    assert "'must_change_password': True" in output
    assert ADMIN_PASSWORD not in output
    assert '$argon2id$' not in output

    snapshot = _snapshot(cli_database)
    assert snapshot['admin_count'] == 1
    assert snapshot['active_admin_count'] == 1
    assert len(snapshot['users']) == 1
    user = snapshot['users'][0]
    assert user['username'] == ADMIN_USERNAME
    assert user['name'] == 'Fase 7.2.1 Admin'
    assert user['email'] is None
    assert user['status'] is UserStatus.PENDING_PASSWORD_CHANGE
    assert user['roles'] == ['ADMIN']
    assert user['must_change_password'] is True
    assert user['password_hash'].startswith('$argon2id$')
    assert user['password_hash'] != ADMIN_PASSWORD
    assert _snapshot(cli_database)['admin_count'] == 1


def test_p721_cli_accepts_valid_email(cli_database, monkeypatch, capsys):
    code, output = _run_create(
        monkeypatch,
        capsys,
        ['phase721-email-ok', 'Fase 7.2.1 Valid Email', 'Phase721@Example.Test'],
        [ADMIN_PASSWORD, ADMIN_PASSWORD],
    )

    assert code == 0
    assert "'created': 'phase721-email-ok'" in output
    snapshot = _snapshot(cli_database)
    assert len(snapshot['users']) == 1
    assert snapshot['users'][0]['email'] == 'phase721@example.test'
    assert snapshot['users'][0]['roles'] == ['ADMIN']


def test_p721_cli_rejects_common_password_with_safe_field_error(cli_database, monkeypatch, capsys):
    rejected_password = 'Backup-Sentinel-2026!'
    code, output = _run_create(
        monkeypatch,
        capsys,
        ['phase721-common', 'Fase 7.2.1 Common', ''],
        [rejected_password, rejected_password],
    )

    assert code == 1
    assert 'create_admin_failed: password: password is too common for this environment' in output
    assert 'ValidationError' not in output
    assert rejected_password not in output
    assert _snapshot(cli_database)['users'] == []


def test_p721_cli_rejects_invalid_email_with_safe_field_error(cli_database, monkeypatch, capsys):
    code, output = _run_create(
        monkeypatch,
        capsys,
        ['phase721-email', 'Fase 7.2.1 Email', 'not-an-email'],
        [ADMIN_PASSWORD, ADMIN_PASSWORD],
    )

    assert code == 1
    assert 'create_admin_failed: email: email is invalid' in output
    assert 'ValidationError' not in output
    assert _snapshot(cli_database)['users'] == []


def test_p721_cli_rejects_mismatched_confirmation_without_partial_user(cli_database, monkeypatch, capsys):
    code, output = _run_create(
        monkeypatch,
        capsys,
        ['phase721-confirm', 'Fase 7.2.1 Confirm', ''],
        [ADMIN_PASSWORD, 'Phase721Confirm!Cobalt9'],
    )

    assert code == 1
    assert 'passwords_do_not_match' in output
    assert _snapshot(cli_database)['users'] == []


def test_p721_cli_rejects_duplicate_username_without_partial_user(cli_database, monkeypatch, capsys):
    first_code, _ = _run_create(
        monkeypatch,
        capsys,
        ['phase721-duplicate', 'Fase 7.2.1 Duplicate', ''],
        [ADMIN_PASSWORD, ADMIN_PASSWORD],
    )
    assert first_code == 0

    second_code, output = _run_create(
        monkeypatch,
        capsys,
        ['phase721-duplicate', 'Fase 7.2.1 Duplicate Again', 'duplicate@example.test'],
        ['Phase721Duplicate!Cobalt9', 'Phase721Duplicate!Cobalt9'],
    )

    assert second_code == 1
    assert 'create_admin_failed: duplicate_username' in output
    snapshot = _snapshot(cli_database)
    assert len(snapshot['users']) == 1
    assert snapshot['users'][0]['name'] == 'Fase 7.2.1 Duplicate'


def _drive_preview_create_admin(script, env, answers):
    prompts = [
        b'Admin username:',
        b'Display name:',
        b'Email (optional):',
        b'Password:',
        b'Confirm password:',
    ]
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(script.parent.parent)
        os.execvpe('/bin/bash', ['/bin/bash', str(script), 'create-admin'], env)
        os._exit(127)

    output = bytearray()
    index = 0
    status = None
    deadline = time.monotonic() + 60
    try:
        while status is None:
            done, wait_status = os.waitpid(pid, os.WNOHANG)
            if done:
                status = wait_status
                break
            if time.monotonic() >= deadline:
                os.kill(pid, signal.SIGKILL)
                _, status = os.waitpid(pid, 0)
                break
            ready, _, _ = select_module.select([fd], [], [], 0.2)
            if not ready:
                continue
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                continue
            if not chunk:
                continue
            output.extend(chunk)
            while index < len(prompts) and prompts[index] in output:
                os.write(fd, answers[index].encode() + b'\n')
                index += 1
        os.set_blocking(fd, False)
        while True:
            try:
                chunk = os.read(fd, 4096)
            except (BlockingIOError, OSError):
                break
            if not chunk:
                break
            output.extend(chunk)
    finally:
        if status is None:
            os.kill(pid, signal.SIGKILL)
            _, status = os.waitpid(pid, 0)
        os.close(fd)
    return os.waitstatus_to_exitcode(status), output.decode('utf-8', errors='replace')


@pytest.mark.skipif(
    not ((ROOT / 'scripts' / 'preview.sh').exists() and (ROOT / '.lab' / 'venv' / 'bin' / 'python').exists()),
    reason='preview launcher or local venv is not available',
)
def test_p721_preview_create_admin_flow_and_admin_status(tmp_path):
    root = ROOT
    script = root / 'scripts' / 'preview.sh'
    state = tmp_path / 'preview'
    env = os.environ.copy()
    env['BS_PREVIEW_STATE'] = str(state)

    prepared = subprocess.run(
        ['/bin/bash', str(script), 'prepare'],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert prepared.returncode == 0, prepared.stdout + prepared.stderr

    code, output = _drive_preview_create_admin(
        script,
        env,
        [
            'phase721-cli',
            'Fase 7.2.1 CLI',
            '',
            'Phase721Cli!Cobalt9',
            'Phase721Cli!Cobalt9',
        ],
    )
    assert code == 0, output
    assert '"created": "phase721-cli"' in output or "'created': 'phase721-cli'" in output
    assert 'Phase721Cli!Cobalt9' not in output
    assert 'ValidationError' not in output

    database = state / 'admin.sqlite3'
    connection = sqlite3.connect(f'file:{database}?mode=ro', uri=True)
    try:
        user = connection.execute(
            'select username, email, status, must_change_password, password_hash from users'
        ).fetchone()
        roles = connection.execute(
            'select r.name from roles r '
            'join user_roles ur on ur.role_id = r.id '
            'join users u on u.id = ur.user_id '
            "where u.username = 'phase721-cli'"
        ).fetchall()
    finally:
        connection.close()
    assert user is not None
    assert user[0] == 'phase721-cli'
    assert user[1] is None
    assert user[2] == 'PENDING_PASSWORD_CHANGE'
    assert user[3] == 1
    assert user[4].startswith('$argon2id$')
    assert roles == [('ADMIN',)]

    status = subprocess.run(
        ['/bin/bash', str(script), 'status'],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert status.returncode == 0, status.stdout + status.stderr
    assert 'Administradores activos: 1' in status.stdout
