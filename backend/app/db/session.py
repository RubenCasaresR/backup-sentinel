"""Database engine and session construction for SQLite (development) and PostgreSQL."""
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


def _sqlite_file(url):
    parsed = make_url(url)
    if parsed.get_backend_name() != 'sqlite':
        return None
    database = parsed.database
    if not database or database == ':memory:':
        return None
    return Path(database)


def create_engine_for(url, echo=False):
    kwargs = {'echo': echo, 'future': True}
    if url.startswith('sqlite'):
        kwargs['connect_args'] = {'check_same_thread': False}
        engine = create_engine(url, **kwargs)

        @event.listens_for(engine, 'connect')
        def _sqlite_pragmas(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute('PRAGMA foreign_keys=ON')
            cursor.close()

        return engine
    kwargs['pool_pre_ping'] = True
    return create_engine(url, **kwargs)


def create_session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def ensure_sqlite_parent(url):
    path = _sqlite_file(url)
    if path is not None:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
