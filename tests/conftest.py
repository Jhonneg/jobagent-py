import os

import pytest
from helpers import ROOT

from jobagent.loaders import load_config, load_master
from jobagent.models import Config, Master


@pytest.fixture(autouse=True)
def no_real_dotenv(monkeypatch):
    """Tests never read the project's .env: it points at the real database (and may hold real keys).

    `main()` would otherwise load ./.env when a test forgets to chdir, and write fixture jobs into the real data.
    Tests pass their settings through `main(env=...)` instead. (test_cli imports load_dotenv directly to test it.)
    """
    monkeypatch.setattr("jobagent.cli.load_dotenv", lambda *_args, **_kwargs: None)


@pytest.fixture(scope="session")
def config() -> Config:
    return load_config(ROOT / "config.json")


@pytest.fixture(scope="session")
def master() -> Master:
    return load_master(ROOT / "master.example.json")


# ---- Postgres (integration tests) ----------------------------------------------------------------
# Run them with the database up:  docker compose up -d db
#   TEST_DATABASE_URL=postgresql+psycopg://jobagent:jobagent@localhost:5433/jobagent_test pytest
# Without TEST_DATABASE_URL they are skipped, so plain `pytest` stays offline.


@pytest.fixture
def pg_engine():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("set TEST_DATABASE_URL to run the Postgres tests (see tests/conftest.py)")
    from sqlalchemy import text

    from jobagent.db import Base
    from jobagent.pg_repository import connect

    assert url.rsplit("/", 1)[-1].endswith("_test"), "TEST_DATABASE_URL must point at a *_test database"
    engine = connect(url)
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.drop_all(engine)  # every test starts from empty tables
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()
