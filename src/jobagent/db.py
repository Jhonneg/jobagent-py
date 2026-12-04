"""Database tables (SQLAlchemy 2.0). These describe storage only: the rest of the code works with the
Pydantic models in models.py, and pg_repository.py converts between the two.

One table per thing we learn about a job, so each can change on its own:
  jobs            what the source published (+ our state: new / saved / dismissed)
  extractions     what the LLM understood (only for jobs that reached the LLM)
  verdicts        our rules' decision; recomputed by `jobagent reevaluate` without new LLM calls
  applications    drafted CV/cover selections (never sent anywhere)
  job_embeddings  one vector per job, for semantic search
  runs            when each pipeline run finished (gives Repository.last_run)
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# text-embedding-3-small returns 1536 numbers per text. Changing the model means a new migration.
EMBEDDING_DIM = 1536


class Base(DeclarativeBase):
    pass


class JobRow(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(Text, primary_key=True)  # e.g. "github:backend-br/vagas#123"
    source: Mapped[str] = mapped_column(Text, index=True)
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    company: Mapped[str | None] = mapped_column(Text)
    labels: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    snippet: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[str] = mapped_column(String(16), default="new")  # new | saved | dismissed


class ExtractionRow(Base):
    __tablename__ = "extractions"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    is_developer_role: Mapped[bool] = mapped_column(Boolean)
    company: Mapped[str | None] = mapped_column(Text)
    remote_region: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(16))
    seniority: Mapped[str] = mapped_column(String(16))
    years_required: Mapped[float | None] = mapped_column(Float)
    stack: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    degree_required: Mapped[bool | None] = mapped_column(Boolean)
    english_level: Mapped[str] = mapped_column(String(16))
    contract: Mapped[str] = mapped_column(String(16))
    salary: Mapped[str | None] = mapped_column(Text)


class VerdictRow(Base):
    __tablename__ = "verdicts"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str] = mapped_column(String(8), index=True)  # pass | reject
    reasons: Mapped[list[str]] = mapped_column(JSONB, default=list)
    flags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    score: Mapped[int] = mapped_column(Integer, index=True)
    commute: Mapped[int | None] = mapped_column(Integer)
    overlap: Mapped[list[str]] = mapped_column(JSONB, default=list)


class ApplicationRow(Base):
    """The latest drafted application per job (Job holds one). Nothing here is ever sent."""

    __tablename__ = "applications"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lang: Mapped[str] = mapped_column(String(4))
    used_llm: Mapped[bool] = mapped_column(Boolean)
    cover: Mapped[str] = mapped_column(Text)
    selection: Mapped[dict[str, Any]] = mapped_column(JSONB)
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list)


class EmbeddingRow(Base):
    __tablename__ = "job_embeddings"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    model: Mapped[str] = mapped_column(Text)
    text_hash: Mapped[str] = mapped_column(String(64))  # sha256 of the embedded text: unchanged -> skip
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    embedded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RunRow(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


def sqlalchemy_url(url: str) -> str:
    """Accept the plain `postgresql://...` URL that Neon (and most hosts) hand out.

    SQLAlchemy reads a bare `postgresql://` as "use psycopg2", which is not installed; we use psycopg 3.
    Also forgives copy-paste leftovers: surrounding spaces and quotes (Neon writes the URL in quotes in .env,
    and a GitHub secret keeps them if they are pasted along).
    """
    url = url.strip()
    if len(url) >= 2 and url[0] == url[-1] and url[0] in "\"'":
        url = url[1:-1].strip()
    if not re.match(r"[a-z][a-z0-9+]*://", url):  # e.g. pasted as "DATABASE_URL=..." or "psql '...'"
        # Never print the URL itself: it holds the password. Four characters are enough to spot a mistake.
        raise ValueError(
            f"DATABASE_URL is not a database URL (it starts with {url[:4]!r}): paste only postgresql://..."
        )
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url
