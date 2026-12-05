"""Request and response shapes for the HTTP API. FastAPI turns these into the OpenAPI schema at /docs.

Details reuse the domain `Job` model, so the API returns the same shape the CLI stores. Lists use `JobSummary`
(no body text), so a page of 50 jobs stays small.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from .models import Job, JobState, Mode

if TYPE_CHECKING:  # the agent module imports LangChain; the API loads it only when the agent is enabled
    from .agent import AgentAnswer

T = TypeVar("T")


class JobSummary(BaseModel):
    id: str
    title: str
    company: str | None
    url: str
    source: str
    posted_at: datetime
    first_seen: datetime  # when the daily run found it (our scan time; posted_at is the board's date)
    state: JobState
    status: Literal["pass", "reject"]
    score: int
    mode: Mode | None  # None when the job never reached the LLM
    city: str | None
    flags: list[str]
    reasons: list[str]

    @classmethod
    def from_job(cls, job: Job) -> JobSummary:
        ex = job.extracted
        return cls(
            id=job.id,
            title=job.title,
            company=(ex.company if ex else None) or job.company,
            url=job.url,
            source=job.source,
            posted_at=job.posted_at,
            first_seen=job.first_seen,
            state=job.state,
            status=job.verdict.status,
            score=job.verdict.score,
            mode=ex.mode if ex else None,
            city=ex.city if ex else None,
            flags=job.verdict.flags,
            reasons=job.verdict.reasons,
        )


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int  # matches before limit/offset, so a client can page
    limit: int
    offset: int


class StateChange(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a typo like {"stat": "saved"} is a 422, not silently ignored

    state: JobState


class SearchHit(BaseModel):
    similarity: float  # 1 - cosine distance: higher is closer
    job: JobSummary


class Health(BaseModel):
    status: Literal["ok"]
    storage: Literal["postgres", "json", "memory"]
    jobs: int
    last_run: datetime | None
    search: bool  # semantic search available (database + embedder configured)


class SkillCount(BaseModel):
    skill: str
    count: int


class WeekCount(BaseModel):
    week: str  # Monday of the week, YYYY-MM-DD
    count: int


class MarketStats(BaseModel):
    jobs: int
    read_by_llm: int
    matches: int
    junior_share: float
    mode_share: dict[str, float]
    commute_bands: dict[str, int]
    per_week: list[WeekCount]


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The whole conversation, oldest first. Capped so one request cannot carry an unbounded (costly) context.
    messages: list[ChatMessage] = Field(min_length=1, max_length=20)


class ChatReply(BaseModel):
    answer: str
    tool_calls: list[dict[str, Any]]  # what the agent did, so the dashboard can show it
    input_tokens: int
    output_tokens: int
    cost_usd: float  # estimate (gpt-4.1-mini prices)
    stopped_by_limit: bool

    @classmethod
    def from_answer(cls, answer: AgentAnswer) -> ChatReply:
        return cls(
            answer=answer.text,
            tool_calls=answer.tool_calls,
            input_tokens=answer.input_tokens,
            output_tokens=answer.output_tokens,
            cost_usd=round(answer.cost_usd, 6),
            stopped_by_limit=answer.stopped_by_limit,
        )
