"""Phase 6 migration adds the automation tables without losing Phase 4 data."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from backend.app.db.session import create_engine_for
from backend.app.models.entities import HostingAccount
from backend.app.models.enums import AccountStatus, ConnectionProtocol

ROOT = Path(__file__).resolve().parents[2]
PHASE4 = '874272c58c9c'


def test_phase6_migration_preserves_existing_data(tmp_path, monkeypatch):
    database = tmp_path / 'existing-phase4.sqlite3'
    url = f"sqlite+pysqlite:///{database}"
    monkeypatch.setenv('SENTINEL_ADMIN_DATABASE_URL', url)
    config = Config(str(ROOT / 'backend' / 'alembic.ini'))
    config.set_main_option('script_location', str(ROOT / 'backend' / 'migrations'))

    command.upgrade(config, PHASE4)
    engine = create_engine_for(url)
    with Session(engine) as session:
        account = HostingAccount(
            name='Preserved Phase Four Account',
            provider='TEST',
            host='example.invalid',
            connection_protocol=ConnectionProtocol.SFTP,
            credentials_reference='secret-ref://test/phase6',
            status=AccountStatus.UNVERIFIED,
        )
        session.add(account)
        session.commit()
        account_id = account.id

    command.upgrade(config, 'head')
    command.check(config)
    tables = set(inspect(engine).get_table_names())
    assert {
        'backup_schedules',
        'schedule_occurrences',
        'job_queue_items',
        'component_health_snapshots',
        'notifications',
    } <= tables
    with engine.connect() as connection:
        row = connection.execute(text('SELECT id, name FROM hosting_accounts')).one()
        assert row.id.replace('-', '') == account_id.hex
        assert row.name == 'Preserved Phase Four Account'

    command.downgrade(config, PHASE4)
    remaining = set(inspect(engine).get_table_names())
    assert 'backup_schedules' not in remaining
    assert 'job_queue_items' not in remaining
    with engine.connect() as connection:
        assert connection.execute(text('SELECT name FROM hosting_accounts')).scalar_one() == 'Preserved Phase Four Account'

    command.upgrade(config, 'head')
    with engine.connect() as connection:
        assert connection.execute(text('SELECT name FROM hosting_accounts')).scalar_one() == 'Preserved Phase Four Account'
    engine.dispose()
