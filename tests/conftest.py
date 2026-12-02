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
