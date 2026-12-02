"""Turn job text into vectors (embeddings) for semantic search.

An embedding is a list of numbers where texts with similar meaning end up close together, so "vaga de
backend com Node" can find a job that says "APIs REST em Node.js" without sharing exact words.

Like the LLM, the embedder is injected: OpenAI in real use, a deterministic fake in tests (no network).
Each job's text is hashed; a job is only (re-)embedded when that hash changes, so we never pay twice.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from .db import EMBEDDING_DIM
from .http import HttpClient, UrllibClient
from .models import Job
from .text import norm

DEFAULT_MODEL = "text-embedding-3-small"
# USD per 1M input tokens for text-embedding-3-small at the time of writing. Only used to print an estimate;
# check OpenAI's pricing page if it matters.
USD_PER_MILLION_TOKENS = 0.02
BATCH_SIZE = 100  # texts per API request


@dataclass(frozen=True)
class EmbedResult:
    vectors: list[list[float]]
    tokens: int


class Embedder(Protocol):
    model: str

    def embed(self, texts: Sequence[str]) -> EmbedResult: ...


class OpenAIEmbedder:
    def __init__(self, api_key: str, http: HttpClient | None = None, model: str = DEFAULT_MODEL) -> None:
        self.api_key = api_key
        self.http = http or UrllibClient(timeout=60)
        self.model = model

    def embed(self, texts: Sequence[str]) -> EmbedResult:
        res = self.http.post(
            "https://api.openai.com/v1/embeddings",
            {"content-type": "application/json", "authorization": f"Bearer {self.api_key}"},
            {"model": self.model, "input": list(texts)},
        )
        if not res.ok:
            raise RuntimeError(f"OpenAI embeddings HTTP {res.status}: {res.text[:200]}")
        data = sorted(res.data["data"], key=lambda d: d["index"])  # keep the input order
        vectors = [[float(x) for x in d["embedding"]] for d in data]
        if len(vectors) != len(texts) or any(len(v) != EMBEDDING_DIM for v in vectors):
            raise RuntimeError(f"unexpected embeddings reply: {len(vectors)} vectors for {len(texts)} texts")
        return EmbedResult(vectors, int((res.data.get("usage") or {}).get("total_tokens", 0)))


class FakeEmbedder:
    """Free and deterministic: each word adds 1 to a slot chosen by its hash ("bag of words").

    Texts that share words get similar vectors, which is enough to test storage and search ordering.
    It knows nothing about meaning: use it for tests and offline demos only (EMBEDDING_PROVIDER=fake).
    """

    model = "fake-bag-of-words"

    def embed(self, texts: Sequence[str]) -> EmbedResult:
        return EmbedResult([self._vector(t) for t in texts], tokens=0)

    @staticmethod
    def _vector(text: str) -> list[float]:
        v = [0.0] * EMBEDDING_DIM
        for word in re.findall(r"[a-z0-9.#+]+", norm(text)):
            v[int(hashlib.sha256(word.encode()).hexdigest(), 16) % EMBEDDING_DIM] += 1.0
        length = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / length for x in v]


def make_embedder(env: Mapping[str, str], http: HttpClient | None = None) -> Embedder:
    if env.get("EMBEDDING_PROVIDER") == "fake":
        return FakeEmbedder()
    key = env.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError(
            "Embeddings use OpenAI: set OPENAI_API_KEY (or EMBEDDING_PROVIDER=fake to try offline)"
        )
    return OpenAIEmbedder(key, http)


# ---- which text, and when to (re-)embed -----------------------------------------------------------


def embedding_text(job: Job) -> str:
    """What a search should match on: title, company, required stack, level, work mode and city.

    No body text: company boilerplate (benefits, "about us") diluted the vectors. The retrieval check
    (`jobagent retrieval-check`, 26 questions) measured recall@3 of 0.97 with this text against 0.91 with
    title + stack + 3000 characters of body (2026-12-02).
    """
    ex = job.extracted
    company = (ex.company if ex else None) or job.company or ""
    if ex is None:
        return f"{job.title}\n{company}"
    return f"{job.title}\n{company}\n{', '.join(ex.stack)}\n{ex.seniority} {ex.mode} {ex.city or ''}"


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class EmbeddingStore(Protocol):
    def embedding_hashes(self) -> dict[str, str]: ...
    def put_embedding(
        self, job_id: str, *, model: str, text_hash: str, vector: list[float], now: datetime
    ) -> None: ...


@dataclass
class EmbedStats:
    embedded: int = 0
    unchanged: int = 0
    tokens: int = 0

    @property
    def estimated_usd(self) -> float:
        return self.tokens / 1_000_000 * USD_PER_MILLION_TOKENS


def embed_jobs(
    jobs: Iterable[Job],
    store: EmbeddingStore,
    embedder: Embedder,
    *,
    now: datetime,
    log: Callable[[str], None] = lambda _msg: None,
) -> EmbedStats:
    """Embed jobs that reached the LLM and whose text changed since the last embedding."""
    stats = EmbedStats()
    known = store.embedding_hashes()
    todo: list[tuple[str, str, str]] = []  # (job id, text, hash)
    for job in jobs:
        if job.extracted is None:
            continue  # rejected by the free checks: not worth embedding
        text = embedding_text(job)
        h = text_hash(text)
        if known.get(job.id) == h:
            stats.unchanged += 1
        else:
            todo.append((job.id, text, h))

    for start in range(0, len(todo), BATCH_SIZE):
        batch = todo[start : start + BATCH_SIZE]
        log(f"embedding {start + 1}-{start + len(batch)} of {len(todo)}")
        result = embedder.embed([text for _, text, _ in batch])
        for (job_id, _, h), vector in zip(batch, result.vectors, strict=True):
            store.put_embedding(job_id, model=embedder.model, text_hash=h, vector=vector, now=now)
        stats.embedded += len(batch)
        stats.tokens += result.tokens
    return stats
