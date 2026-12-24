"""Run by Alembic. The database address comes from database.py."""

from alembic import context
from sqlalchemy import create_engine, pool

from avyukt_backend.database import engine_url

engine = create_engine(engine_url(context.config.attributes["url"]), poolclass=pool.NullPool)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
