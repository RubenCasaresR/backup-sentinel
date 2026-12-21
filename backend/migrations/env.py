"""Alembic environment for the independent administrative database."""
from logging.config import fileConfig

from alembic import context

import backend.app.models  # noqa: F401  (registers all tables on Base.metadata)
from backend.app.core.config import Settings
from backend.app.db.base import Base
from backend.app.db.session import create_engine_for, ensure_sqlite_parent

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = Settings()
config.set_main_option('sqlalchemy.url', settings.database_url.replace('%', '%%'))
target_metadata = Base.metadata


def run_migrations_offline():
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={'paramstyle': 'named'},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    ensure_sqlite_parent(settings.database_url)
    engine = create_engine_for(settings.database_url)
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=engine.dialect.name == 'sqlite',
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
