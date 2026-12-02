"""A small retrieval check: does semantic search put the right jobs in its top 3?

`tests/retrieval/questions.json` holds 20-30 questions, each with the job ids a good search should return.
For each way of building the embedded text (a "variant"), we embed every job and every question, rank jobs by
cosine similarity, and measure recall@3: the share of expected jobs that appear in the top 3 (when a question
expects more than 3 jobs, finding any 3 of them counts as full marks).

This is deliberately the ceiling for evaluation in this project (he said): no reranking, no hybrid search.
Everything is computed in memory, so trying a variant never touches the stored embeddings.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from .embeddings import BATCH_SIZE, Embedder, embedding_text
from .models import Job

K = 3


def full_text(job: Job) -> str:
    """The text embedded before 2026-12-02: title, company, stack and 3000 characters of body."""
    stack = ", ".join(job.extracted.stack) if job.extracted else ""
    company = (job.extracted.company if job.extracted else None) or job.company or ""
    return f"{job.title}\n{company}\n{stack}\n{job.body[:3000]}"


VARIANTS: dict[str, Callable[[Job], str]] = {
    "short": embedding_text,  # what `jobagent embed` stores now: structured facts only
    "full": full_text,  # the earlier choice, kept for comparison
}


class Question(BaseModel):
    question: str
    expected: list[str]


class QuestionFile(BaseModel):
    questions: list[Question]


def load_questions(path: Path) -> list[Question]:
    return QuestionFile.model_validate_json(path.read_text(encoding="utf-8")).questions


def recall_at_k(ranked_ids: Sequence[str], expected: Sequence[str], k: int = K) -> float:
    found = len(set(ranked_ids[:k]) & set(expected))
    return found / min(len(expected), k)


@dataclass
class VariantResult:
    name: str
    recall: float  # mean recall@3 over all questions
    misses: list[str]  # questions where no expected job made the top 3


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / ((math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))) or 1.0)


def _embed_all(embedder: Embedder, texts: list[str]) -> list[list[float]]:
    vectors: list[list[float]] = []
    for start in range(0, len(texts), BATCH_SIZE):
        vectors += embedder.embed(texts[start : start + BATCH_SIZE]).vectors
    return vectors


def run_check(
    questions: Sequence[Question],
    jobs: Sequence[Job],
    embedder: Embedder,
    variants: Sequence[str] = ("short", "full"),
) -> list[VariantResult]:
    pool = [j for j in jobs if j.extracted is not None]  # the same jobs `embed` covers
    ids = {j.id for j in pool}
    unknown = sorted({e for q in questions for e in q.expected} - ids)
    if unknown:
        raise ValueError(
            f"questions expect jobs that are not in the database (or were never extracted): {unknown}"
        )

    query_vectors = _embed_all(embedder, [q.question for q in questions])
    results = []
    for name in variants:
        job_vectors = _embed_all(embedder, [VARIANTS[name](j) for j in pool])
        scores, misses = [], []
        for q, qv in zip(questions, query_vectors, strict=True):
            ranked = sorted(zip(pool, job_vectors, strict=True), key=lambda jv: -_cosine(qv, jv[1]))
            score = recall_at_k([j.id for j, _ in ranked], q.expected)
            scores.append(score)
            if score == 0:
                misses.append(q.question)
        results.append(VariantResult(name, sum(scores) / len(scores), misses))
    return results
