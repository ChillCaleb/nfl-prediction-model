"""Run migrations through a supplied database URL or render PostgreSQL SQL."""

import os

from alembic import context
from sqlalchemy import Connection, create_engine
from sqlalchemy.pool import NullPool

from database.models import Base


# Run the revision using the caller's connection and transaction context.
def run_on_connection(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


# Render SQL without requiring a connection, or run against DATABASE_URL.
def run_migrations() -> None:
    if context.is_offline_mode():
        context.configure(
            dialect_name="postgresql",
            target_metadata=Base.metadata,
            literal_binds=True,
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    supplied_connection = context.config.attributes.get("connection")
    if supplied_connection is not None:
        run_on_connection(supplied_connection)
        return

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL before running an online migration.")

    engine = create_engine(database_url, poolclass=NullPool)
    with engine.connect() as connection:
        run_on_connection(connection)


run_migrations()
