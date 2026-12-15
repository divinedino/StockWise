"""Alembic environment, wired to StockWise's metadata and settings."""

import os
import sys
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

# Make `app` importable regardless of the working directory.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from alembic import context  # noqa: E402

from app.database import Base  # noqa: E402
import app.models  # noqa: E402,F401  (registers every table on Base.metadata)

config = context.config

if config.config_file_name is not None and config.get_section("logger_alembic"):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _resolve_url() -> str:
    """Precedence: alembic.ini override, then STOCKWISE_DATABASE_URL, then default."""
    configured = config.get_main_option("sqlalchemy.url")
    if configured:
        # configparser treats % specially; undo the escaping applied by callers.
        return configured.replace("%%", "%")
    return os.getenv("STOCKWISE_DATABASE_URL", "sqlite:///./stockwise.db")


def run_migrations_offline() -> None:
    context.configure(
        url=_resolve_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,  # SQLite-friendly ALTERs
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _resolve_url()
    connectable = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
