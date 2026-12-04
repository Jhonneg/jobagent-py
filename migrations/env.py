"""Alembic entry point. Reads DATABASE_URL (from the environment or .env) and the tables from jobagent.db.

Usage:  alembic upgrade head                       apply all migrations
        alembic revision --autogenerate -m "..."   draft a new migration after changing db.py (review it!)
"""

import os
from pathlib import Path

from alembic import context
from sqlalchemy import create_engine

from jobagent.cli import load_dotenv
from jobagent.db import Base, sqlalchemy_url

env = dict(os.environ)
load_dotenv(Path(".env"), env)
url = env.get("DATABASE_URL")
if not url:
    raise SystemExit(
        "Set DATABASE_URL (see .env.example), e.g. postgresql+psycopg://jobagent:jobagent@localhost:5433/jobagent"
    )

url = sqlalchemy_url(url)  # Neon hands out plain postgresql:// URLs
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: print the SQL instead of running it."""
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    with create_engine(url).connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
