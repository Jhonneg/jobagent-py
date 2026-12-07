import pytest
from helpers import NOW, fixture_postings

from jobagent.models import Posting
from jobagent.pipeline import process_postings
from jobagent.repository import InMemoryRepository, JsonFileRepository


def verdict(repo, n):
    return repo.get(f"github:fixture/vagas#{n}").verdict


def test_pipeline_end_to_end_on_fixtures_with_the_offline_extractor(config):
    repo = InMemoryRepository()
    stats = process_postings(fixture_postings(), config=config, repo=repo, llm=None, now=NOW)

    assert verdict(repo, 1).status == "pass"  # remote junior Node/React
    assert verdict(repo, 2).status == "pass"  # hybrid São Bernardo
    assert verdict(repo, 3).status == "reject"  # senior label, no LLM call
    assert repo.get("github:fixture/vagas#3").extracted is None
    assert verdict(repo, 4).status == "reject"  # Joinville
    assert verdict(repo, 5).status == "reject"  # Java only
    assert verdict(repo, 6).status == "pass"  # São Paulo borderline, 1 year
    assert any("no limite" in f for f in verdict(repo, 6).flags)
    assert verdict(repo, 7).status == "reject"  # 3 years
    assert stats.new == 7
    assert stats.prefiltered == 1

    again = process_postings(fixture_postings(), config=config, repo=repo, llm=None, now=NOW)
    assert again.new == 0
    assert again.seen == 7
    assert repo.last_run == NOW


def test_the_run_asks_the_repository_for_all_ids_once_not_once_per_posting(config):
    """From Brazil each database query to Neon took ~0.5 s: 1,400 per-posting checks looked like a hang."""

    class CountingRepo(InMemoryRepository):
        calls = {"has": 0, "get": 0, "ids": 0, "all": 0}

        def has(self, job_id: str) -> bool:
            self.calls["has"] += 1
            return super().has(job_id)

        def get(self, job_id: str):  # noqa: ANN202
            self.calls["get"] += 1
            return super().get(job_id)

        def ids(self) -> set[str]:
            self.calls["ids"] += 1
            return super().ids()

        def all(self):  # noqa: ANN202
            self.calls["all"] += 1
            return super().all()

    repo = CountingRepo()
    process_postings(fixture_postings(), config=config, repo=repo, llm=None, now=NOW)
    twice = [*fixture_postings(), *fixture_postings()]  # the same posting from two sources in one run
    stats = process_postings(twice, config=config, repo=repo, llm=None, now=NOW)
    # one load per run (all stored jobs: ids for "seen", titles for duplicates), nothing per posting
    assert repo.calls == {"has": 0, "get": 0, "ids": 0, "all": 2}
    assert (stats.seen, stats.new) == (14, 0)

    messages: list[str] = []
    process_postings([*fixture_postings()] * 2, config=config, repo=InMemoryRepository(), llm=None, now=NOW,
                     log=messages.append)  # fmt: skip
    assert messages[0] == "checking postings against 0 stored jobs"  # never silent before the loop


def test_pipeline_old_postings_skipped_llm_cap_respected_failures_retried_not_stored(config):
    from datetime import UTC, datetime

    repo = InMemoryRepository()
    later = datetime(2027, 3, 1, tzinfo=UTC)
    too_old = process_postings(fixture_postings(), config=config, repo=repo, llm=None, now=later)
    assert too_old.too_old == 7
    assert repo.all() == []

    capped = process_postings(
        fixture_postings(),
        config=config.model_copy(update={"max_llm_calls_per_run": 2}),
        repo=repo,
        llm=None,
        now=NOW,
    )
    assert capped.extracted == 2
    assert capped.capped == 4  # 7 new - 1 prefiltered - 2 extracted

    def boom(_system: str, _user: str) -> str:
        raise RuntimeError("boom")

    logs: list[str] = []
    failing_repo = InMemoryRepository()
    failed = process_postings(
        fixture_postings(), config=config, repo=failing_repo, llm=boom, now=NOW, log=logs.append
    )
    assert failed.errors == 6
    assert len(failing_repo.all()) == 1  # only the prefiltered one is stored; the 6 failures will be retried
    assert any("boom" in line for line in logs)
    assert logs[1].startswith("extracting 1 (max 100): ")  # progress before every LLM call (after "checking")


def test_pipeline_with_board_postings_non_dev_skipped_missing_date_is_first_seen_company_stored(config):
    def board(n: int, title: str) -> Posting:
        return Posting(
            id=f"lever:x#{n}", source="lever:x", url=f"https://jobs.lever.co/x/{n}", title=title,
            body="Node.js e PostgreSQL", company="Acme", location="Diadema, SP", workplace="hybrid" if n == 1 else None,
        )  # fmt: skip

    repo = InMemoryRepository()
    postings = [
        board(1, "Desenvolvedor Backend Júnior"),
        board(2, "Analista de Marketing"),
        board(3, "Staff Software Engineer"),
    ]
    stats = process_postings(postings, config=config, repo=repo, llm=None, now=NOW)
    assert stats.not_dev == 1
    assert len(repo.all()) == 2  # marketing was not stored at all
    ok = repo.get("lever:x#1")
    assert ok.verdict.status == "pass"
    assert ok.company == "Acme"
    assert ok.posted_at == NOW
    assert "o cargo diz sênior" in repo.get("lever:x#3").verdict.reasons[0]


def test_json_file_repository_round_trips_and_writes_atomically(config, tmp_path):
    path = tmp_path / "nested" / "jobs.json"
    repo = JsonFileRepository(path)
    process_postings(fixture_postings(), config=config, repo=repo, llm=None, now=NOW)
    repo.save()
    assert not path.with_suffix(".json.tmp").exists()

    reloaded = JsonFileRepository(path)
    assert reloaded.last_run == NOW
    assert {j.id: j for j in reloaded.all()} == {j.id: j for j in repo.all()}
    assert reloaded.has("github:fixture/vagas#1")

    path.write_text("{ not json", encoding="utf-8")
    with pytest.raises(ValueError):
        JsonFileRepository(path)
