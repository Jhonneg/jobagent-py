"""EXPERIMENTAL, off by default.

Gupy's public job-portal endpoint is NOT officially documented (Gupy's own developer docs cover only the
customer-facing API). Third-party tools describe https://portal.api.gupy.io/api/v1/jobs as public,
unauthenticated and paginated by offset, but the parameter and field names below are from memory and
UNVERIFIED. Read Gupy's terms of use and look at a real response before enabling it.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any
from urllib.parse import urlencode

from ..dates import parse_dt
from ..http import HttpClient
from ..models import Posting
from ..text import strip_html
from .github import SourceError

_WORKPLACE = {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite", "onsite": "onsite"}
PAGE_SIZE = 10


def to_gupy_posting(job: Mapping[str, Any]) -> Posting:
    workplace = _WORKPLACE.get(str(job.get("workplaceType") or "").lower())
    if workplace is None and job.get("isRemoteWork"):
        workplace = "remote"
    place = ", ".join(str(x) for x in (job.get("city"), job.get("state")) if x)
    return Posting(
        id=f"gupy:{job.get('id')}",
        source="gupy:portal",
        url=job.get("jobUrl") or job.get("url") or "",
        title=job.get("name") or job.get("title") or "",
        company=job.get("careerPageName") or job.get("companyName"),
        body=strip_html(job.get("description")),
        location=place or None,
        workplace=workplace,
        labels=[],
        posted_at=parse_dt(job.get("publishedDate")),
    )


def fetch_gupy(
    http: HttpClient,
    *,
    terms: Sequence[str],
    cities: Sequence[str | None] = (None,),
    state: str | None = None,
    max_pages: int = 2,
    delay_ms: int = 800,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Posting]:
    out: list[Posting] = []
    for term in terms:
        for city in cities:
            for page in range(max_pages):
                query: dict[str, Any] = {"jobName": term}
                if city:
                    query["city"] = city
                if state:
                    query["state"] = state
                query.update(limit=PAGE_SIZE, offset=page * PAGE_SIZE)
                res = http.get(
                    f"https://portal.api.gupy.io/api/v1/jobs?{urlencode(query)}",
                    {"accept": "application/json", "user-agent": "job-agent (personal use)"},
                )
                if not res.ok:
                    raise SourceError(f"Gupy HTTP {res.status}")
                data = res.data
                items = (data.get("data") or data.get("jobs") or []) if isinstance(data, dict) else data or []
                postings = (to_gupy_posting(j) for j in items)
                out.extend(p for p in postings if p.url.startswith("https://"))
                if len(items) < PAGE_SIZE:
                    break
                sleep(delay_ms / 1000)  # be polite: one request at a time, with a pause
    return out
