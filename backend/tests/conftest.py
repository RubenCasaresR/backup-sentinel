"""Pytest fixtures for the Phase 3 administrative API.

All tests use a temporary SQLite file, TestClient (in-process) and no network
services. They are intentionally small enough to run under the resource hold.
"""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.core.config import Settings
from backend.app.db.base import Base
from backend.app.db.session import create_engine_for
from backend.app.main import create_app
from backend.app.services.demo import seed_demo
from backend.tests.auth_helpers import authenticate_client, ensure_admin, login


@pytest.fixture()
def settings(tmp_path):
    return Settings(database_url=f"sqlite+pysqlite:///{tmp_path / 'admin.sqlite3'}", environment='test')


@pytest.fixture()
def engine(settings):
    engine = create_engine_for(settings.database_url)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def application(settings, engine):
    return create_app(settings, engine)


@pytest.fixture()
def client(application):
    with TestClient(application) as test_client:
        authenticate_client(test_client, application)
        yield test_client


@pytest.fixture()
def operator_client(application):
    with TestClient(application) as test_client:
        authenticate_client(test_client, application, roles=('OPERATOR',), username='pytest-operator')
        yield test_client


@pytest.fixture()
def auditor_client(application):
    with TestClient(application) as test_client:
        authenticate_client(test_client, application, roles=('AUDITOR',), username='pytest-auditor')
        yield test_client


@pytest.fixture()
def viewer_client(application):
    with TestClient(application) as test_client:
        authenticate_client(test_client, application, roles=('VIEWER',), username='pytest-viewer')
        yield test_client


@pytest.fixture()
def seeded_client(application):
    ensure_admin(application)
    with application.state.session_factory() as session:
        result = seed_demo(session)
    assert result['seeded'] is True
    with TestClient(application) as test_client:
        login(test_client)
        yield test_client


@pytest.fixture()
def db_session(application):
    with application.state.session_factory() as session:
        yield session


@pytest.fixture()
def seeded_session(application):
    with application.state.session_factory() as session:
        result = seed_demo(session)
        assert result['seeded'] is True
        yield session


@pytest.fixture()
def storage_settings(tmp_path):
    return Settings(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'storage-admin.sqlite3'}",
        environment='test',
        storage_roots=(
            ('primary', str(tmp_path / 'authorized-storage' / 'primary')),
            ('secondary', str(tmp_path / 'authorized-storage' / 'secondary')),
        ),
        storage_minimum_free_bytes=0,
        storage_max_scan_files=50,
    )


@pytest.fixture()
def storage_application(storage_settings):
    engine = create_engine_for(storage_settings.database_url)
    Base.metadata.create_all(engine)
    app = create_app(storage_settings, engine)
    yield app
    engine.dispose()


@pytest.fixture()
def storage_client(storage_application):
    with TestClient(storage_application) as test_client:
        authenticate_client(test_client, storage_application)
        yield test_client


@pytest.fixture()
def storage_session(storage_application):
    with storage_application.state.session_factory() as session:
        yield session
