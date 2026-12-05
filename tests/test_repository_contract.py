"""One set of tests for every Repository: in-memory, JSON file and Postgres must behave the same.

The Postgres case needs the database container (see tests/conftest.py) and is skipped without it.
"""

import pytest
from helpers import NOW, POSTED, make_job

from jobagent.apply import draft_application
from jobagent.models import Verdict
from jobagent.repository import InMemoryRepository, JsonFileRepository


@pytest.fixture(params=["memory", "json", pytest.param("postgres", marks=pytest.mark.integration)])
def repo(request, tmp_path):
    if request.param == "memory":
        return InMemoryRepository()
    if request.param == "json":
        return JsonFileRepository(tmp_path / "jobs.json")
    from jobagent.pg_repository import PostgresRepository

    return PostgresRepository(request.getfixturevalue("pg_engine"))


def test_empty_repository(repo):
    assert repo.all() == []
    assert repo.get("nope") is None
    assert not repo.has("nope")
    assert repo.ids() == set()
    assert repo.last_run is None


def test_put_get_round_trips_every_field_including_application(repo, master):
    job = make_job(labels=["Júnior", "Remoto"], state="saved")
    job = job.model_copy(update={"application": draft_application(master, job, None, now=NOW)})
    repo.put(job)
    repo.save()
    assert repo.has(job.id)
    assert repo.ids() == {job.id}
    assert repo.get(job.id) == job
    assert repo.all() == [job]


def test_put_replaces_the_job_and_removes_a_dropped_extraction(repo):
    repo.put(make_job())
    rejected = make_job(extracted=None, verdict=Verdict(status="reject", reasons=["title says senior"]))
    repo.put(rejected)
    stored = repo.get(rejected.id)
    assert stored == rejected
    assert stored.extracted is None
    assert len(repo.all()) == 1


def test_last_run_keeps_the_latest_value(repo):
    repo.last_run = POSTED
    repo.last_run = NOW
    assert repo.last_run == NOW


def test_jobs_with_the_same_title_are_kept_apart_by_id(repo):
    repo.put(make_job(id="a#1"))
    repo.put(make_job(id="b#2"))
    assert {j.id for j in repo.all()} == {"a#1", "b#2"}
