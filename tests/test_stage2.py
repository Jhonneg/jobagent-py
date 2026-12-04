"""Stage 2 behaviour: embeddings (idempotent, batched), reevaluate (no LLM), pandas analytics, search."""

from datetime import datetime

import pandas as pd
import pytest
from helpers import NOW, FakeHttp, make_job, ok_json

from jobagent.analytics import (
    commute_bands,
    jobs_frame,
    junior_share,
    mode_share,
    postings_per_week,
    top_skills,
)
from jobagent.db import EMBEDDING_DIM
from jobagent.embeddings import (
    EmbedResult,
    FakeEmbedder,
    OpenAIEmbedder,
    embed_jobs,
    embedding_text,
    make_embedder,
)
from jobagent.filter import evaluate
from jobagent.http import HttpResponse
from jobagent.models import Posting, Verdict
from jobagent.pipeline import reevaluate

# ---- embeddings ----------------------------------------------------------------------------------


class MemoryStore:
    def __init__(self) -> None:
        self.rows: dict[str, tuple[str, list[float]]] = {}

    def embedding_hashes(self) -> dict[str, str]:
        return {job_id: h for job_id, (h, _) in self.rows.items()}

    def put_embedding(
        self, job_id: str, *, model: str, text_hash: str, vector: list[float], now: datetime
    ) -> None:
        self.rows[job_id] = (text_hash, vector)


class CountingEmbedder(FakeEmbedder):
    def __init__(self) -> None:
        self.calls: list[int] = []

    def embed(self, texts):  # noqa: ANN001, ANN201
        self.calls.append(len(texts))
        return super().embed(texts)


def test_embed_only_new_or_changed_jobs_and_skip_the_ones_without_extraction():
    store, embedder = MemoryStore(), CountingEmbedder()
    jobs = [make_job(id="a"), make_job(id="b"), make_job(id="senior", extracted=None)]

    first = embed_jobs(jobs, store, embedder, now=NOW)
    assert (first.embedded, first.unchanged) == (2, 0)
    assert "senior" not in store.rows  # rejected for free: not worth paying to embed

    again = embed_jobs(jobs, store, embedder, now=NOW)
    assert (again.embedded, again.unchanged) == (0, 2)
    assert embedder.calls == [2]  # the second run made no API call at all

    edited = [make_job(id="a", title="Desenvolvedor Python Júnior"), make_job(id="b")]
    third = embed_jobs(edited, store, embedder, now=NOW)
    assert (third.embedded, third.unchanged) == (1, 1)

    body_only = [make_job(id="a", title="Desenvolvedor Python Júnior", body="Novo texto."), make_job(id="b")]
    assert embed_jobs(body_only, store, embedder, now=NOW).embedded == 0  # the body is not embedded: no cost


def test_embed_sends_batches_of_100():
    embedder = CountingEmbedder()
    embed_jobs([make_job(id=f"j{i}") for i in range(250)], MemoryStore(), embedder, now=NOW)
    assert embedder.calls == [100, 100, 50]


def test_embedding_text_has_the_structured_facts_but_no_body():
    text = embedding_text(make_job())
    for part in ("Desenvolvedor Backend Júnior", "Acme", "node.js, express", "junior hybrid Diadema"):
        assert part in text
    assert "PostgreSQL e Docker" not in text  # body text (and its boilerplate) is left out on purpose


def test_fake_vectors_are_unit_length_and_similar_texts_are_closer():
    a, b, c = FakeEmbedder().embed(["node express api", "api node postgres", "java spring oracle"]).vectors
    assert len(a) == EMBEDDING_DIM
    assert abs(sum(x * x for x in a) - 1) < 1e-9

    def cos(x, y):
        return sum(p * q for p, q in zip(x, y, strict=True))

    assert cos(a, b) > cos(a, c)


def test_openai_embedder_keeps_input_order_counts_tokens_and_reports_errors():
    vec = [0.1] * EMBEDDING_DIM
    reply = {"data": [{"index": 1, "embedding": [0.2] * EMBEDDING_DIM}, {"index": 0, "embedding": vec}],
             "usage": {"total_tokens": 42}}  # fmt: skip
    http = ok_json(reply)
    result = OpenAIEmbedder("k", http).embed(["first", "second"])
    assert result.vectors[0] == vec  # sorted back by index
    assert result.tokens == 42
    assert http.calls[0].body == {"model": "text-embedding-3-small", "input": ["first", "second"]}
    assert http.calls[0].headers["authorization"] == "Bearer k"

    with pytest.raises(RuntimeError, match="HTTP 401"):
        OpenAIEmbedder("bad", FakeHttp(lambda _c: HttpResponse(401, text="no"))).embed(["x"])
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        make_embedder({})
    assert isinstance(make_embedder({"EMBEDDING_PROVIDER": "fake"}), FakeEmbedder)
    assert isinstance(EmbedResult([], 0), EmbedResult)


# ---- reevaluate ----------------------------------------------------------------------------------


def test_reevaluate_applies_a_config_change_without_any_llm(config):
    extracted = {"mode": "hybrid", "city": "São Paulo", "seniority": "junior", "stack": ["node.js"]}
    sp = make_job(id="sp", extracted=extracted)
    sp = sp.model_copy(
        update={"verdict": evaluate(_posting(sp), sp.extracted, config, NOW)}
    )  # as the run stored it
    senior = make_job(
        id="senior", extracted=None, verdict=Verdict(status="reject", reasons=["title says senior"])
    )
    assert sp.verdict.status == "pass"  # São Paulo is ~75 min: within the 60 + 30 borderline

    assert reevaluate([sp, senior], config, NOW) == []  # same rules, same day: nothing changes

    stricter = config.model_copy(
        update={
            "profile": config.profile.model_copy(update={"max_commute_minutes": 30, "borderline_minutes": 0})
        }
    )
    changed = reevaluate([sp, senior], stricter, NOW)  # the function takes no LLM at all
    assert [(old.id, old.verdict.status, new.verdict.status) for old, new in changed] == [
        ("sp", "pass", "reject")
    ]
    assert "min from home" in changed[0][1].verdict.reasons[0]


def _posting(job):  # noqa: ANN001, ANN202
    return Posting(id=job.id, source=job.source, url=job.url, title=job.title, posted_at=job.posted_at)


# ---- analytics -----------------------------------------------------------------------------------


@pytest.fixture
def frame() -> pd.DataFrame:
    jobs = [
        make_job(id="1", extracted={"mode": "remote", "seniority": "junior", "stack": ["node.js", "react"]}),
        make_job(id="2", extracted={"mode": "hybrid", "city": "Diadema", "seniority": "junior", "stack": ["node.js"]},
                 verdict=Verdict(status="pass", commute=15)),
        make_job(id="3", extracted={"mode": "onsite", "city": "Joinville", "seniority": "mid", "stack": ["java"]},
                 verdict=Verdict(status="reject")),
        make_job(id="4", extracted=None, verdict=Verdict(status="reject"), posted_at=datetime(2026, 11, 17, tzinfo=NOW.tzinfo)),
    ]  # fmt: skip
    return jobs_frame(jobs)


def test_top_skills_counts_extracted_postings(frame):
    assert top_skills(frame).to_dict() == {"node.js": 2, "react": 1, "java": 1}


def test_mode_share_and_junior_share(frame):
    assert mode_share(frame).round(2).to_dict() == {"remote": 0.33, "hybrid": 0.33, "onsite": 0.33}
    assert junior_share(frame) == 0.5  # 2 junior of 4 stored; the prefiltered one counts as not junior
    assert junior_share(jobs_frame([])) == 0.0


def test_commute_bands(frame):
    bands = commute_bands(frame).to_dict()
    assert bands["remote"] == 1
    assert bands["<= 30 min"] == 1
    assert bands["city not in commute table"] == 1
    assert sum(bands.values()) == 3  # only the extracted postings


def test_postings_per_week_groups_by_monday(frame):
    weeks = {str(k.date()): v for k, v in postings_per_week(frame).items()}
    assert weeks == {"2026-11-16": 1, "2026-11-23": 3}  # Nov 17 -> week of Mon 16; Nov 26 -> Mon 23


# ---- Postgres: embeddings stored as vectors, nearest-neighbour search -----------------------------


@pytest.mark.integration
def test_postgres_embeddings_are_idempotent_and_search_orders_by_meaning(pg_engine):
    from jobagent.pg_repository import PostgresRepository

    repo = PostgresRepository(pg_engine)
    node = make_job(
        id="node",
        title="Dev Node.js",
        body="APIs REST com Node.js e Express",
        extracted={"stack": ["node.js"]},
    )
    java = make_job(
        id="java", title="Dev Java", body="Java, Spring Boot e Oracle", extracted={"stack": ["java"]}
    )
    for job in (node, java):
        repo.put(job)

    embedder = FakeEmbedder()
    assert embed_jobs(repo.all(), repo, embedder, now=NOW).embedded == 2
    assert embed_jobs(repo.all(), repo, embedder, now=NOW).embedded == 0  # nothing changed, nothing paid

    query = embedder.embed(["vaga node.js express api rest"]).vectors[0]
    hits = repo.nearest(query, limit=2)
    assert [job_id for job_id, _ in hits] == ["node", "java"]
    assert hits[0][1] < hits[1][1]


def test_plain_postgres_urls_use_psycopg3():
    from jobagent.db import sqlalchemy_url

    neon = "postgresql://u:p@ep-x.sa-east-1.aws.neon.tech/neondb?sslmode=require"
    assert (
        sqlalchemy_url(neon) == "postgresql+psycopg://u:p@ep-x.sa-east-1.aws.neon.tech/neondb?sslmode=require"
    )
    assert sqlalchemy_url("postgres://u@h/db") == "postgresql+psycopg://u@h/db"
    assert sqlalchemy_url("postgresql+psycopg://u@h/db") == "postgresql+psycopg://u@h/db"
    # copy-paste leftovers: quotes from .env and stray whitespace
    assert (
        sqlalchemy_url(' "postgresql://u:p@h/db?sslmode=require"\n')
        == "postgresql+psycopg://u:p@h/db?sslmode=require"
    )
    assert sqlalchemy_url("'postgres://u@h/db'") == "postgresql+psycopg://u@h/db"


def test_a_non_url_fails_without_showing_the_secret():
    import pytest

    from jobagent.db import sqlalchemy_url

    for pasted in (
        "DATABASE_URL_UNPOOLED=postgresql://u:SECRETPASS@h/db",
        "psql 'postgresql://u:SECRETPASS@h/db'",
    ):
        with pytest.raises(ValueError) as err:
            sqlalchemy_url(pasted)
        assert "SECRETPASS" not in str(err.value)
