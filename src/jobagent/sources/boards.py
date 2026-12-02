"""Adapters for company job boards that publish a documented, unauthenticated JSON API:

  Greenhouse  https://docs.greenhouse.io/job-board.html
  Lever       https://github.com/lever/postings-api
  Ashby       https://developers.ashbyhq.com/docs/public-job-posting-api

Each one returns postings in the same shape as sources/github.py (plus company, location, workplace).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from ..dates import parse_dt
from ..http import HttpClient
from ..models import Company, Posting
from ..text import strip_html
from .github import SourceError

HEADERS = {"accept": "application/json", "user-agent": "job-agent (personal use)"}
_WORKPLACE = {"on-site": "onsite", "onsite": "onsite", "remote": "remote", "hybrid": "hybrid"}


def _workplace(value: Any) -> str | None:
    return _WORKPLACE.get(str(value or "").lower())  # "unspecified" -> None


@dataclass(frozen=True)
class Adapter:
    url: Callable[[str], str]
    parse: Callable[[Any, str], list[dict[str, Any]]]  # (json, slug) -> raw fields


def _greenhouse(data: Any, slug: str) -> list[dict[str, Any]]:
    return [
        {
            "id": f"greenhouse:{slug}#{j.get('id')}",
            "url": j.get("absolute_url"),
            "title": j.get("title") or "",
            "body": strip_html(j.get("content")),
            "location": (j.get("location") or {}).get("name"),
            "workplace": None,
            "posted_at": parse_dt(j.get("updated_at")),  # "last updated", not first published
        }
        for j in (data or {}).get("jobs", [])
    ]


def _lever(data: Any, slug: str) -> list[dict[str, Any]]:
    out = []
    for j in data if isinstance(data, list) else []:
        parts = [
            j.get("descriptionPlain"),
            *(f"{x.get('text')}\n{strip_html(x.get('content'))}" for x in j.get("lists") or []),
            j.get("additionalPlain"),
        ]
        out.append(
            {
                "id": f"lever:{slug}#{j.get('id')}",
                "url": j.get("hostedUrl"),
                "title": j.get("text") or "",
                "body": "\n".join(p for p in parts if p),
                "location": (j.get("categories") or {}).get("location"),
                "workplace": _workplace(j.get("workplaceType")),
                "posted_at": parse_dt(j.get("createdAt")),  # not in the documented fields; None when absent
            }
        )
    return out


def _ashby(data: Any, slug: str) -> list[dict[str, Any]]:
    out = []
    for j in (data or {}).get("jobs", []):
        city = ((j.get("address") or {}).get("postalAddress") or {}).get("addressLocality")
        out.append(
            {
                "id": f"ashby:{slug}#{j.get('jobUrl')}",
                "url": j.get("jobUrl"),
                "title": j.get("title") or "",
                "body": j.get("descriptionPlain") or "",
                "location": city or j.get("location"),
                "workplace": _workplace(j.get("workplaceType")),
                "posted_at": parse_dt(j.get("publishedAt")),
            }
        )
    return out


ADAPTERS: dict[str, Adapter] = {
    "greenhouse": Adapter(
        lambda slug: f"https://boards-api.greenhouse.io/v1/boards/{quote(slug, safe='')}/jobs?content=true",
        _greenhouse,
    ),
    "lever": Adapter(
        lambda slug: f"https://api.lever.co/v0/postings/{quote(slug, safe='')}?mode=json", _lever
    ),
    "ashby": Adapter(
        lambda slug: f"https://api.ashbyhq.com/posting-api/job-board/{quote(slug, safe='')}", _ashby
    ),
}


def fetch_board(company: Company, http: HttpClient) -> list[Posting]:
    adapter = ADAPTERS.get(company.platform)
    if adapter is None:
        raise SourceError(f'unknown platform "{company.platform}" (use: {", ".join(ADAPTERS)})')
    res = http.get(adapter.url(company.slug), HEADERS)
    if not res.ok:
        raise SourceError(f"HTTP {res.status}")
    postings = []
    for raw in adapter.parse(res.data, company.slug):
        url = raw["url"]
        if not url or not str(url).startswith("https://"):
            continue  # drops javascript: links and anything that is not https
        postings.append(
            Posting(
                **raw,
                source=f"{company.platform}:{company.slug}",
                company=company.name or company.slug,
                labels=[],
            )
        )
    return postings


def probe_slug(slug: str, http: HttpClient) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Which platforms host this slug, and how many jobs? Returns (hits, errors).

    A 404 means "not on this platform"; anything else (network down, 5xx) is reported as an error,
    so a dead network never looks like "not found".
    """
    hits: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for platform in ADAPTERS:
        try:
            jobs = fetch_board(Company(platform=platform, slug=slug, name=slug), http)
            hits.append(
                {
                    "platform": platform,
                    "slug": slug,
                    "count": len(jobs),
                    "sample": [j.title for j in jobs[:3]],
                }
            )
        except Exception as err:  # noqa: BLE001
            if "HTTP 404" not in str(err):
                errors.append({"platform": platform, "message": str(err)})
    return hits, errors
