"""Pydantic models: the shape of every file we read and every record we keep.

Files you edit by hand (config.json, watchlist.json, master.json) use camelCase keys, so the
models read those aliases. Records we write ourselves (jobs, extractions) use snake_case.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Mode = Literal["remote", "hybrid", "onsite", "unknown"]
Workplace = Literal["remote", "hybrid", "onsite"]
Seniority = Literal["intern", "junior", "mid", "senior", "unknown"]
EnglishLevel = Literal["none", "basic", "intermediate", "advanced", "fluent", "unknown"]
Contract = Literal["CLT", "PJ", "intern", "unknown"]
JobState = Literal["new", "saved", "dismissed"]


class _FileModel(BaseModel):
    """Base for hand-edited JSON files: camelCase keys, unknown keys (like "_note") ignored."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="ignore")


# ---- config.json -------------------------------------------------------------------------------


class Source(_FileModel):
    type: str = "github-issues"
    repo: str
    labels: list[str] = Field(default_factory=list)


class Profile(_FileModel):
    home: str
    max_commute_minutes: int = Field(ge=0)
    borderline_minutes: int = Field(ge=0)
    max_years_required: float = Field(ge=0)
    min_stack_overlap: int = Field(ge=0)
    degree_finishing: bool
    stack: list[str]
    # Values are minutes; the file also holds a "_note" string, which lookup_commute skips.
    commute_minutes_from_home: dict[str, int | str]


class Config(_FileModel):
    sources: list[Source]
    max_pages: int = Field(default=3, ge=1)
    max_age_days: int = Field(default=30, ge=0)
    max_llm_calls_per_run: int = Field(default=100, ge=0)
    profile: Profile


# ---- watchlist.json ----------------------------------------------------------------------------


class Company(_FileModel):
    name: str | None = None
    platform: str  # greenhouse | lever | ashby (checked when fetching, with a clear error)
    slug: str


class GupyConfig(_FileModel):
    enabled: bool = False
    terms: list[str] = Field(default_factory=list)
    state: str | None = None
    cities: list[str] = Field(default_factory=list)
    max_pages: int = Field(default=2, ge=1)


class Watchlist(_FileModel):
    companies: list[Company] = Field(default_factory=list)
    gupy: GupyConfig = Field(default_factory=GupyConfig)


# ---- master.json: the ONLY source of facts for CVs and cover notes -------------------------------


class Contact(_FileModel):
    name: str
    location: str
    email: str
    phone: str
    portfolio: str | None = None
    github: str | None = None
    linkedin: str | None = None


class Project(_FileModel):
    id: str
    name: str
    tech: list[str]
    bullets: list[str]
    link: str | None = None


class Experience(_FileModel):
    role: str
    org: str
    period: str
    place: str = ""
    bullets: list[str]
    link: str | None = None
    show_on_cv: bool = True  # false: still one of his facts, but left off the CV (e.g. the painter job)


class Education(_FileModel):
    course: str
    school: str
    period: str
    place: str = ""
    notes: str | None = None


class Language(_FileModel):
    name: str
    level: str
    detail: str | None = None


class Master(_FileModel):
    contact: Contact
    summaries: dict[str, str]
    skills: dict[str, list[str]]
    projects: list[Project]
    experience: list[Experience]
    education: list[Education]
    languages: list[Language]


# ---- records we create -------------------------------------------------------------------------


class _Record(BaseModel):
    """Base for records we create and return from the API.

    Fields with defaults are always present in what we send, so the API schema marks them required:
    the dashboard's generated types then need no `undefined` checks."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class Posting(BaseModel):
    """A job posting as collected from a source, before any filtering."""

    id: str
    source: str
    url: str
    title: str = ""
    body: str = ""
    labels: list[str] = Field(default_factory=list)
    posted_at: datetime | None = None
    company: str | None = None
    location: str | None = None
    workplace: Workplace | None = None


class Extraction(_Record):
    """What the LLM (or the offline heuristic) understood from a posting. Always validated."""

    is_developer_role: bool = True
    company: str | None = None
    remote_region: str | None = None
    city: str | None = None
    mode: Mode = "unknown"
    seniority: Seniority = "unknown"
    years_required: float | None = None
    stack: list[str] = Field(default_factory=list)
    degree_required: bool | None = None
    english_level: EnglishLevel = "unknown"
    contract: Contract = "unknown"
    salary: str | None = None


class Verdict(_Record):
    status: Literal["pass", "reject"]
    reasons: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    score: int = 0
    commute: int | None = None
    overlap: list[str] = Field(default_factory=list)


class KeywordHit(_Record):
    """One keyword the posting asks for, and whether the CV covers it (see ats.py)."""

    keyword: str  # our name for it, e.g. "Node.js"
    term: str  # how the posting writes it, e.g. "NodeJS"
    kind: Literal["tech", "topic", "soft", "language"]
    # on_cv: the CV contains it. in_facts: master.json backs it up, but this CV does not show it.
    # missing: not in his facts, so it is never added (a gap to know about, not to hide).
    status: Literal["on_cv", "in_facts", "missing"]


class Selection(_Record):
    """Which true facts from master.json a given job should see."""

    variant: Literal["backend", "fullstack", "ai"]
    project_ids: list[str]
    skills: dict[str, list[str]]
    matched_tech: list[str] = Field(default_factory=list)
    # Keywords the posting uses that his facts back up: {keyword: the posting's spelling}. The CV and the
    # cover note use these spellings. Empty in drafts made before keyword matching existed.
    posting_terms: dict[str, str] = Field(default_factory=dict)
    keywords: list[KeywordHit] = Field(default_factory=list)  # filled when the application is drafted


class Application(_Record):
    generated_at: datetime
    lang: Literal["en", "pt"]
    used_llm: bool
    cover: str
    selection: Selection
    warnings: list[str] = Field(default_factory=list)


class Job(_Record):
    """A posting we kept, with what we learned about it."""

    id: str
    source: str
    url: str
    title: str
    company: str | None = None
    labels: list[str] = Field(default_factory=list)
    posted_at: datetime
    snippet: str = ""
    body: str = ""
    first_seen: datetime
    state: JobState = "new"
    extracted: Extraction | None = None
    verdict: Verdict
    application: Application | None = None


class RunStats(BaseModel):
    seen: int = 0
    new: int = 0
    too_old: int = 0
    not_dev: int = 0
    prefiltered: int = 0
    extracted: int = 0
    passed: int = 0
    rejected: int = 0
    errors: int = 0
    capped: int = 0
    duplicates: int = 0  # the same job already stored from another source (dedupe.py)
