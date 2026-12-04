"""
Alembic environment — async migrations against Postgres.
"""

import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from cyrenza.config import get_settings
from cyrenza.db import Base

# Import all models so they register with Base.metadata
from cyrenza.models import (  # noqa: F401
    ArtifactRow,
    ConversationRow,
    MessageRow,
    TenantRow,
    UsageEventRow,
    UserRow,
    VaultFileRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Migrations may use a separately privileged identity. Local tests and
# development fall back to DATABASE_URL when MIGRATION_DATABASE_URL is empty.
settings = get_settings()
config.set_main_option(
    "sqlalchemy.url",
    settings.migration_database_url or settings.database_url,
)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode — generates SQL script."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations in 'online' mode — async engine."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
