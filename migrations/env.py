"""Environment Alembic. URL migrasi dari PDP_MIGRATION_DATABASE_URL."""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from packages.db.models import Base
from packages.db.session import normalize_database_url

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _url() -> str:
    url = os.environ.get("PDP_MIGRATION_DATABASE_URL") or os.environ.get(
        "DATABASE_URL", ""
    )
    if not url:
        raise RuntimeError(
            "PDP_MIGRATION_DATABASE_URL wajib diisi untuk menjalankan migrasi"
        )
    # Alembic berjalan sinkron, gunakan driver psycopg bila tersedia atau
    # asyncpg tidak dapat dipakai di sini. Operator memasang psycopg untuk
    # migrasi, lihat requirements.txt.
    normalized = normalize_database_url(url)
    return normalized.replace("postgresql+asyncpg://", "postgresql+psycopg://")


def run_migrations_offline() -> None:
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _url()
    connectable = engine_from_config(
        configuration, prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
