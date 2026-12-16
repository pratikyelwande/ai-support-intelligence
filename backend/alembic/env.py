"""Migrations use the same environment as the application, or an isolated test connection."""

import os

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.engine import Connection

from backend.app.models import Base


def migrate(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(url="postgresql+psycopg://", literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
elif "connection" in context.config.attributes:
    migrate(context.config.attributes["connection"])
else:
    engine = create_engine(os.environ["DATABASE_URL"], hide_parameters=True)
    with engine.connect() as connection:
        migrate(connection)
    engine.dispose()
