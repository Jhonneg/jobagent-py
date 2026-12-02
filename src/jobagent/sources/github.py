"""Reads job postings published as GitHub issues (public API, no scraping).

An optional GITHUB_TOKEN raises the rate limit; unauthenticated is fine for a few runs a day.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlencode

from ..dates import parse_dt
from ..http import HttpClient
from ..models import Posting

PER_PAGE = 100


class SourceError(RuntimeError):
    """A source failed (HTTP error, unknown platform). The caller skips that source and keeps going."""


def to_posting(repo: str, issue: Mapping[str, Any]) -> Posting:
    labels = [(label if isinstance(label, str) else label.get("name")) for label in issue.get("labels") or []]
    return Posting(
        id=f"github:{repo}#{issue['number']}",
        source=repo,
        url=issue.get("html_url") or "",
        title=issue.get("title") or "",
        body=issue.get("body") or "",
        labels=[label for label in labels if label],
        posted_at=parse_dt(issue.get("created_at")),
    )


def fetch_issues(
    repo: str,
    http: HttpClient,
    *,
    labels: Sequence[str] = (),
    max_pages: int = 3,
    token: str | None = None,
) -> list[Posting]:
    headers = {"accept": "application/vnd.github+json", "user-agent": "job-agent"}
    if token:
        headers["authorization"] = f"Bearer {token}"

    out: list[Posting] = []
    for page in range(1, max_pages + 1):
        query = {"state": "open", "per_page": PER_PAGE, "page": page, "sort": "created", "direction": "desc"}
        if labels:
            query["labels"] = ",".join(labels)
        res = http.get(f"https://api.github.com/repos/{repo}/issues?{urlencode(query)}", headers)
        if not res.ok:
            raise SourceError(f"GitHub {repo} page {page}: HTTP {res.status}")
        items = res.data or []
        out.extend(
            to_posting(repo, i) for i in items if "pull_request" not in i
        )  # PRs also appear in /issues
        if len(items) < PER_PAGE:
            break
    return out
