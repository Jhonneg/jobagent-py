"""The same job from two sources is handled once, before any LLM call (dedupe.py + the pipeline)."""

from datetime import timedelta

from helpers import NOW, POSTED, posting

from jobagent.dedupe import DuplicateIndex, dedupe_key
from jobagent.pipeline import process_postings
from jobagent.repository import InMemoryRepository

TITLE = "[Híbrido / São Paulo] Desenvolvedor Full Stack Júnior na Hause Tech"


def issue(repo: str, number: int, title: str = TITLE, **overrides):  # noqa: ANN201
    """A GitHub-issue posting, as backend-br/frontendbr/react-brasil give them (no company field)."""
    return posting(
        id=f"github:{repo}#{number}",
        source=repo,
        url=f"https://github.com/{repo}/issues/{number}",
        title=title,
        body="Vaga júnior, Node.js e React, híbrido em São Paulo.",
        **overrides,
    )


def test_key_ignores_tags_case_accents_and_punctuation():
    assert dedupe_key(TITLE, None) == dedupe_key("desenvolvedor full-stack junior na HAUSE TECH!", None)
    assert dedupe_key("Software Engineer", "Nubank") != dedupe_key("Software Engineer", "Stone")
    assert dedupe_key("[Remoto]", None) == ""  # nothing left to compare: never a duplicate


def test_only_another_source_close_in_time_is_a_duplicate():
    index = DuplicateIndex()
    index.add(job_id="a#1", source="backend-br/vagas", title=TITLE, company=None, posted_at=POSTED)

    def original(source: str, days: int = 0, title: str = TITLE) -> str | None:
        return index.original_of(
            source=source, title=title, company=None, posted_at=POSTED + timedelta(days=days)
        )

    assert original("frontendbr/vagas") == "a#1"
    assert original("frontendbr/vagas", days=-3) == "a#1"
    # the same source: a board can list several openings with one title, each its own job
    assert original("backend-br/vagas") is None
    assert original("frontendbr/vagas", days=15) is None  # weeks apart: a new opening
    assert original("frontendbr/vagas", title="Desenvolvedor Backend Júnior na Hause Tech") is None
    assert original("frontendbr/vagas", title="[Remoto]") is None  # empty key


def test_a_cross_posted_job_is_stored_once_and_read_by_the_llm_once(config):
    repo = InMemoryRepository()
    three = [issue("backend-br/vagas", 1), issue("frontendbr/vagas", 2), issue("react-brasil/vagas", 3)]
    stats = process_postings(three, config=config, repo=repo, llm=None, now=NOW)

    assert [j.id for j in repo.all()] == ["github:backend-br/vagas#1"]  # the first source collected wins
    assert (stats.new, stats.extracted, stats.duplicates) == (1, 1, 2)


def test_a_later_run_skips_the_copy_of_a_stored_job(config):
    repo = InMemoryRepository()
    process_postings([issue("backend-br/vagas", 1)], config=config, repo=repo, llm=None, now=NOW)
    messages: list[str] = []
    stats = process_postings(
        [issue("frontendbr/vagas", 2, posted_at=POSTED + timedelta(days=1))],
        config=config,
        repo=repo,
        llm=None,
        now=NOW + timedelta(days=1),
        log=messages.append,
    )
    assert (stats.duplicates, stats.extracted) == (1, 0)
    assert len(repo.all()) == 1
    assert "duplicate of github:backend-br/vagas#1: github:frontendbr/vagas#2" in messages


def test_openings_with_one_title_on_one_board_are_all_kept(config):
    repo = InMemoryRepository()
    board = [
        posting(
            id=f"greenhouse:acme#{n}", source="greenhouse:acme", title="Desenvolvedor Júnior", company="Acme"
        )
        for n in (1, 2)
    ]
    stats = process_postings(board, config=config, repo=repo, llm=None, now=NOW)
    assert stats.duplicates == 0 and len(repo.all()) == 2
