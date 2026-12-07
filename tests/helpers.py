"""Shared test helpers: paths, a fixed "now", a fake HTTP client, and small builders."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jobagent.extract import normalize_extraction
from jobagent.http import HttpResponse
from jobagent.models import Job, Posting, Verdict
from jobagent.sources.github import to_posting

ROOT = Path(__file__).resolve().parent.parent
FIXTURE_FILE = ROOT / "tests" / "fixtures" / "issues.json"
NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
POSTED = datetime(2026, 11, 26, 0, 0, tzinfo=UTC)


def fixture_postings() -> list[Posting]:
    return [to_posting("fixture/vagas", i) for i in json.loads(FIXTURE_FILE.read_text(encoding="utf-8"))]


def ex(**overrides: Any):  # noqa: ANN201 - returns jobagent.models.Extraction
    """A valid extraction for a junior hybrid job in Diadema, with overrides (LLM-style camelCase keys)."""
    raw = {
        "isDeveloperRole": True,
        "mode": "hybrid",
        "city": "Diadema",
        "seniority": "junior",
        "stack": ["Node.js"],
    }
    return normalize_extraction({**raw, **overrides})


def posting(posted_at: datetime | None = POSTED, **overrides: Any) -> Posting:
    defaults: dict[str, Any] = {
        "id": "x",
        "source": "s",
        "url": "https://example.com/x",
        "posted_at": posted_at,
    }
    return Posting(**{**defaults, **overrides})


DEFAULT_EXTRACTED = {
    "stack": ["node.js", "express", "postgresql", "docker"],
    "company": "Acme",
    "mode": "hybrid",
    "city": "Diadema",
    "seniority": "junior",
    "contract": "unknown",
}


def make_job(**overrides: Any) -> Job:
    """A stored job that passed the filters. `extracted` replaces the default dict as a whole."""
    extracted = overrides.pop("extracted", DEFAULT_EXTRACTED)
    fields: dict[str, Any] = {
        "id": "lever:x#1",
        "source": "lever:x",
        "url": "https://jobs.lever.co/x/1",
        "title": "Desenvolvedor Backend Júnior",
        "company": "Acme",
        "labels": [],
        "posted_at": POSTED,
        "body": "Node.js, Express, PostgreSQL e Docker.",
        "first_seen": NOW,
        "verdict": Verdict(status="pass", flags=["remote"], score=80, overlap=["node.js"]),
    }
    fields.update(overrides)
    return Job(extracted=normalize_extraction(extracted) if extracted is not None else None, **fields)


@dataclass
class Call:
    method: str
    url: str
    headers: Mapping[str, str]
    body: Any = None


class FakeHttp:
    """Records every call and answers with whatever `handler(call)` returns (or raises)."""

    def __init__(self, handler: Callable[[Call], HttpResponse]) -> None:
        self.handler = handler
        self.calls: list[Call] = []

    def get(self, url: str, headers: Mapping[str, str] | None = None) -> HttpResponse:
        call = Call("GET", url, dict(headers or {}))
        self.calls.append(call)
        return self.handler(call)

    def post(self, url: str, headers: Mapping[str, str], body: Mapping[str, Any]) -> HttpResponse:
        call = Call("POST", url, dict(headers), body)
        self.calls.append(call)
        return self.handler(call)


def ok_json(data: Any) -> FakeHttp:
    return FakeHttp(lambda _call: HttpResponse(200, data=data))


class MemoryVectors:
    """A tiny stand-in for pgvector: exact cosine distance over vectors kept in a dict."""

    def __init__(self) -> None:
        self.vectors: dict[str, list[float]] = {}

    def embedding_hashes(self) -> dict[str, str]:
        return {}

    def put_embedding(self, job_id, *, model, text_hash, vector, now):  # noqa: ANN001, ANN201
        self.vectors[job_id] = vector

    def nearest(self, vector: list[float], limit: int = 10) -> list[tuple[str, float]]:
        def distance(v: list[float]) -> float:
            dot = sum(a * b for a, b in zip(v, vector, strict=True))
            return 1 - dot / (math.sqrt(sum(a * a for a in v)) * math.sqrt(sum(b * b for b in vector)) or 1)

        return sorted(((job_id, distance(v)) for job_id, v in self.vectors.items()), key=lambda x: x[1])[
            :limit
        ]
