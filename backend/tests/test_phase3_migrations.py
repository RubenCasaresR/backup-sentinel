"""Alembic migration test for the independent SQLite administrative schema."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from backend.app.db.session import create_engine_for

ROOT = Path(__file__).resolve().parents[2]


def test_20_alembic_upgrade_check_and_downgrade(tmp_path, monkeypatch):
    database = tmp_path / 'migration.sqlite3'
    url = f"sqlite+pysqlite:///{database}"
    monkeypatch.setenv('SENTINEL_ADMIN_DATABASE_URL', url)
    config = Config(str(ROOT / 'backend' / 'alembic.ini'))
    config.set_main_option('script_location', str(ROOT / 'backend' / 'migrations'))

    command.upgrade(config, 'head')
    engine = create_engine_for(url)
    tables = set(inspect(engine).get_table_names())
    assert {'hosting_accounts', 'systems', 'backup_jobs', 'backup_artifacts', 'restore_requests', 'audit_events'} <= tables
    assert 'alembic_version' in tables
    command.check(config)
    command.downgrade(config, 'base')
    remaining = set(inspect(engine).get_table_names())
    engine.dispose()
    assert 'hosting_accounts' not in remaining
    assert 'alembic_version' in remaining
