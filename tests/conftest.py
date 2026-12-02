import os

import pytest
from helpers import ROOT

from jobagent.loaders import load_config, load_master
from jobagent.models import Config, Master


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
