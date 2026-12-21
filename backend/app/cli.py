"""Command line operations for the administrative development database."""
import argparse
import getpass

from pydantic import ValidationError
from sqlalchemy import inspect, select

from backend.app.core.config import Settings
from backend.app.core.errors import APIError
from backend.app.db.base import Base
from backend.app.db.session import (
    create_engine_for,
    create_session_factory,
    ensure_sqlite_parent,
)
from backend.app.models import (
    Agent,
    Alert,
    BackupArtifact,
    BackupJob,
    BackupPolicy,
    BackupSchedule,
    HostingAccount,
    JobQueueItem,
    Notification,
    RestoreRequest,
    ScheduleOccurrence,
    StorageLocation,
    System,
    User,
)
from backend.app.schemas.security import UserCreate
from backend.app.services.demo import seed_demo
from backend.app.services.security import create_user

PASSWORD_REQUIREMENTS = (
    'Password requirements: 12-1024 characters, at least 6 distinct characters, '
    'no leading or trailing whitespace, and no common terms.'
)


def _validation_error_message(error):
    details = []
    for item in error.errors(include_url=False, include_input=False):
        field = '.'.join(str(part) for part in item.get('loc', ())) or 'input'
        message = ' '.join(str(item.get('msg', 'invalid value')).split())
        message = message.removeprefix('Value error, ')
        details.append(f'{field}: {message}')
    return '; '.join(details) or 'invalid input'


def main(argv=None):
    parser = argparse.ArgumentParser(prog='backup-sentinel-admin')
    parser.add_argument('command', choices=('init', 'create-admin', 'seed-demo', 'status'))
    args = parser.parse_args(argv)
    settings = Settings()
    ensure_sqlite_parent(settings.database_url)
    engine = create_engine_for(settings.database_url)
    factory = create_session_factory(engine)
    if args.command == 'init':
        Base.metadata.create_all(engine)
        print(f'initialized {engine.dialect.name} administrative schema')
        return 0
    with factory() as session:
        if args.command == 'create-admin':
            print(PASSWORD_REQUIREMENTS)
            username = input('Admin username: ').strip()
            name = input('Display name: ').strip()
            email = input('Email (optional): ').strip() or None
            password = getpass.getpass('Password: ')
            confirmation = getpass.getpass('Confirm password: ')
            if password != confirmation:
                print('passwords_do_not_match')
                return 1
            try:
                user = create_user(
                    session,
                    UserCreate(name=name, username=username, email=email, password=password, roles=['ADMIN']),
                    must_change_password=True,
                )
            except ValidationError as error:
                print(f'create_admin_failed: {_validation_error_message(error)}')
                return 1
            except (APIError, ValueError) as error:
                print(f'create_admin_failed: {getattr(error, "code", type(error).__name__)}')
                return 1
            print({'created': user.username, 'roles': ['ADMIN'], 'must_change_password': True})
            return 0
        if args.command == 'seed-demo':
            result = seed_demo(session)
            print(result)
            return 0
        tables = inspect(engine).get_table_names()
        if not tables:
            print('database_not_initialized')
            return 1
        counts = {
            'hosting_accounts': len(session.scalars(select(HostingAccount)).all()),
            'systems': len(session.scalars(select(System)).all()),
            'agents': len(session.scalars(select(Agent)).all()),
            'policies': len(session.scalars(select(BackupPolicy)).all()),
            'jobs': len(session.scalars(select(BackupJob)).all()),
            'artifacts': len(session.scalars(select(BackupArtifact)).all()),
            'storage_locations': len(session.scalars(select(StorageLocation)).all()),
            'alerts': len(session.scalars(select(Alert)).all()),
            'restore_requests': len(session.scalars(select(RestoreRequest)).all()),
            'schedules': len(session.scalars(select(BackupSchedule)).all()),
            'schedule_occurrences': len(session.scalars(select(ScheduleOccurrence)).all()),
            'queue_jobs': len(session.scalars(select(JobQueueItem)).all()),
            'notifications': len(session.scalars(select(Notification)).all()),
            'users': len(session.scalars(select(User)).all()),
        }
        print({'database': engine.dialect.name, 'mode': 'SIMULATED', 'real_operations_enabled': False, 'counts': counts})
        return 0


if __name__ == '__main__':
    raise SystemExit(main())
