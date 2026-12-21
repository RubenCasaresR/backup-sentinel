"""Phase 4 migration must preserve existing Phase 3 administrative data."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from backend.app.db.session import create_engine_for
from backend.app.models.entities import HostingAccount
from backend.app.models.enums import AccountStatus, ConnectionProtocol

ROOT = Path(__file__).resolve().parents[2]
INITIAL = '18679ef42aad'


def test_31_phase4_migration_preserves_existing_data(tmp_path, monkeypatch):
    database = tmp_path / 'existing-phase3.sqlite3'
    url = f"sqlite+pysqlite:///{database}"
    monkeypatch.setenv('SENTINEL_ADMIN_DATABASE_URL', url)
    config = Config(str(ROOT / 'backend' / 'alembic.ini'))
    config.set_main_option('script_location', str(ROOT / 'backend' / 'migrations'))

    command.upgrade(config, INITIAL)
    engine = create_engine_for(url)
    with Session(engine) as session:
        account = HostingAccount(
            name='Preserved Account',
            provider='TEST',
            host='example.invalid',
            connection_protocol=ConnectionProtocol.SFTP,
            credentials_reference='secret-ref://test/preserved',
            status=AccountStatus.UNVERIFIED,
        )
        session.add(account)
        session.commit()
        account_id = account.id

    command.upgrade(config, 'head')
    command.check(config)
    assert {'storage_capacity_snapshots', 'storage_reconciliation_reports', 'backup_copies'} <= set(inspect(engine).get_table_names())
    with engine.connect() as connection:
        row = connection.execute(text('SELECT id, name FROM hosting_accounts')).one()
        assert row.id.replace('-', '') == account_id.hex
        assert row.name == 'Preserved Account'

    command.downgrade(config, INITIAL)
    remaining = set(inspect(engine).get_table_names())
    assert 'backup_copies' not in remaining
    with engine.connect() as connection:
        assert connection.execute(text('SELECT name FROM hosting_accounts')).scalar_one() == 'Preserved Account'

    command.upgrade(config, 'head')
    with engine.connect() as connection:
        assert connection.execute(text('SELECT name FROM hosting_accounts')).scalar_one() == 'Preserved Account'
    engine.dispose()
