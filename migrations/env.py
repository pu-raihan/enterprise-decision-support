"""Alembic environment; connection configuration remains explicit."""

from alembic import context

from backend.persistence.database import (
    _normalize_database_url,
    create_database_engine,
    database_url_from_env,
)
from backend.persistence.models import Base

config = context.config
target_metadata = Base.metadata


def _migration_url() -> str:
    # An explicitly configured URL takes precedence over the environment. When
    # using Config.set_main_option, escape URL percent signs as %% for ConfigParser.
    configured_url = config.get_main_option("sqlalchemy.url")
    if configured_url and configured_url.strip():
        return _normalize_database_url(configured_url)
    return database_url_from_env()


def run_migrations_offline() -> None:
    context.configure(
        url=_migration_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Avoid putting an environment URL into ConfigParser, which would require
    # percent escaping and could unnecessarily retain credentials in config.
    engine = create_database_engine(_migration_url())
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()