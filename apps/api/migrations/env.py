"""Alembic environment: URL from aimantra settings; metadata from every domain module's models."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context

import aimantra.models  # noqa: F401  (registers every table)
from aimantra.core.db import Base, get_engine

config = context.config
if config.config_file_name and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata
# procrastinate manages its own tables; never autogenerate changes for them
EXCLUDE_PREFIX = "procrastinate_"


def include_name(name: str | None, type_: str, _parent: object) -> bool:
    return not (type_ == "table" and name and name.startswith(EXCLUDE_PREFIX))


def run_migrations_offline() -> None:
    context.configure(
        url=get_engine().url.render_as_string(hide_password=False),
        target_metadata=target_metadata,
        literal_binds=True,
        include_name=include_name,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    with get_engine().connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, include_name=include_name)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
