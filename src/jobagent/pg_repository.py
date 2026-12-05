"""PostgreSQL implementation of the Repository protocol, plus the embedding store.

The pipeline and the CLI only see `Repository`; they never import SQLAlchemy. This module converts between
the Pydantic `Job` and the tables in db.py. Every `put` commits at once, so Ctrl+C or a crash in the middle
of a run never loses jobs that were already extracted (and paid for).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Engine, create_engine, delete, func, select
from sqlalchemy.orm import Session

from .db import ApplicationRow, EmbeddingRow, ExtractionRow, JobRow, RunRow, VerdictRow, sqlalchemy_url
from .models import Application, Extraction, Job, Selection, Verdict

_EXTRACTION_FIELDS = list(Extraction.model_fields)


def connect(database_url: str) -> Engine:
    """`postgresql+psycopg://user:pass@host:port/db` (or plain `postgresql://`).

    pool_pre_ping checks a connection before use, so a restarted container or a Neon database that scaled
    to zero (it sleeps after 5 idle minutes) gives a fresh connection instead of an error.
    """
    return create_engine(sqlalchemy_url(database_url), pool_pre_ping=True)


# ---- Job <-> rows -------------------------------------------------------------------------------


def _to_job(row: JobRow, ext: ExtractionRow | None, verdict: VerdictRow, app: ApplicationRow | None) -> Job:
    return Job(
        id=row.id,
        source=row.source,
        url=row.url,
        title=row.title,
        company=row.company,
        labels=list(row.labels or []),
        posted_at=row.posted_at,
        first_seen=row.first_seen,
        snippet=row.snippet,
        body=row.body,
        state=row.state,
        extracted=Extraction.model_validate({f: getattr(ext, f) for f in _EXTRACTION_FIELDS})
        if ext
        else None,
        verdict=Verdict(
            status=verdict.status,
            reasons=verdict.reasons,
            flags=verdict.flags,
            score=verdict.score,
            commute=verdict.commute,
            overlap=verdict.overlap,
        ),
        application=(
            Application(
                generated_at=app.generated_at,
                lang=app.lang,
                used_llm=app.used_llm,
                cover=app.cover,
                selection=Selection.model_validate(app.selection),
                warnings=app.warnings,
            )
            if app
            else None
        ),
    )


def _write_job(session: Session, job: Job) -> None:
    session.merge(
        JobRow(
            id=job.id,
            source=job.source,
            url=job.url,
            title=job.title,
            company=job.company,
            labels=job.labels,
            posted_at=job.posted_at,
            first_seen=job.first_seen,
            snippet=job.snippet,
            body=job.body,
            state=job.state,
        )
    )
    session.flush()  # the job row must exist before rows that point to it

    if job.extracted is None:
        session.execute(delete(ExtractionRow).where(ExtractionRow.job_id == job.id))
    else:
        session.merge(ExtractionRow(job_id=job.id, **job.extracted.model_dump()))

    session.merge(VerdictRow(job_id=job.id, **job.verdict.model_dump()))

    if job.application is None:
        session.execute(delete(ApplicationRow).where(ApplicationRow.job_id == job.id))
    else:
        a = job.application
        session.merge(
            ApplicationRow(
                job_id=job.id,
                generated_at=a.generated_at,
                lang=a.lang,
                used_llm=a.used_llm,
                cover=a.cover,
                selection=a.selection.model_dump(mode="json"),
                warnings=a.warnings,
            )
        )


# ---- the repository -----------------------------------------------------------------------------


class PostgresRepository:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @property
    def last_run(self) -> datetime | None:
        with Session(self.engine) as s:
            return s.scalar(select(func.max(RunRow.finished_at)))

    @last_run.setter
    def last_run(self, value: datetime | None) -> None:
        """The pipeline sets this at the end of a run; we keep one row per run."""
        if value is None:
            return
        with Session(self.engine) as s, s.begin():
            s.add(RunRow(finished_at=value))

    def has(self, job_id: str) -> bool:
        with Session(self.engine) as s:
            return s.get(JobRow, job_id) is not None

    def ids(self) -> set[str]:
        with Session(self.engine) as s:
            return set(s.scalars(select(JobRow.id)))

    def get(self, job_id: str) -> Job | None:
        jobs = self._load(job_id)
        return jobs[0] if jobs else None

    def put(self, job: Job) -> None:
        with Session(self.engine) as s, s.begin():  # commits when the block ends
            _write_job(s, job)

    def all(self) -> list[Job]:
        return self._load(None)

    def save(self) -> None:
        """Nothing to do: every put() has already committed."""

    def _load(self, job_id: str | None) -> list[Job]:
        """Read jobs with their extraction, verdict and application: 4 simple queries, not one per job."""

        jobs_q = select(JobRow).order_by(JobRow.first_seen, JobRow.id)
        ext_q = select(ExtractionRow)
        verdict_q = select(VerdictRow)
        app_q = select(ApplicationRow)
        if job_id is not None:
            jobs_q = jobs_q.where(JobRow.id == job_id)
            ext_q = ext_q.where(ExtractionRow.job_id == job_id)
            verdict_q = verdict_q.where(VerdictRow.job_id == job_id)
            app_q = app_q.where(ApplicationRow.job_id == job_id)

        with Session(self.engine) as s:
            jobs = list(s.scalars(jobs_q))
            extractions = {r.job_id: r for r in s.scalars(ext_q)}
            verdicts = {r.job_id: r for r in s.scalars(verdict_q)}
            applications = {r.job_id: r for r in s.scalars(app_q)}
            return [
                _to_job(j, extractions.get(j.id), verdicts[j.id], applications.get(j.id))
                for j in jobs
                if j.id in verdicts  # put() always writes a verdict; skip anything half-written
            ]

    # ---- embeddings (Postgres only: the JSON file has nowhere to keep vectors) -------------------

    def embedding_hashes(self) -> dict[str, str]:
        """job id -> hash of the text that was embedded, to skip jobs whose text has not changed."""
        with Session(self.engine) as s:
            return {r.job_id: r.text_hash for r in s.scalars(select(EmbeddingRow))}

    def put_embedding(
        self, job_id: str, *, model: str, text_hash: str, vector: list[float], now: datetime
    ) -> None:
        with Session(self.engine) as s, s.begin():
            s.merge(
                EmbeddingRow(
                    job_id=job_id, model=model, text_hash=text_hash, embedding=vector, embedded_at=now
                )
            )

    def nearest(self, vector: list[float], limit: int = 10) -> list[tuple[str, float]]:
        """Job ids closest to `vector` by cosine distance (0 = same direction, 2 = opposite).

        An exact scan: at a few thousand rows it is fast enough, so there is no ANN index yet.
        """
        distance = EmbeddingRow.embedding.cosine_distance(vector)
        with Session(self.engine) as s:
            result = s.execute(select(EmbeddingRow.job_id, distance).order_by(distance).limit(limit))
            return [(job_id, float(d)) for job_id, d in result]
