"""Spot the same job posted in two sources, before paying for an LLM call.

Real case (2026-12-07): one company posted the same issue in backend-br/vagas, frontendbr/vagas and
react-brasil/vagas, so it was stored three times. That one was senior (rejected by the free prefilter);
a junior one would have been read by the LLM three times and listed three times on the dashboard and in
the digest.

The rule: same title and company (ignoring case, accents, punctuation and tags such as "[Remoto]"), a
DIFFERENT source, and posted within DUPLICATE_WINDOW_DAYS of each other. Two postings from the same source
are never merged: a company board often lists several openings with one title (one per team), and each has
its own id and link.

Pure functions, no I/O: the pipeline gives it the stored jobs once per run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from .text import norm

DUPLICATE_WINDOW_DAYS = 14

_TAGS = re.compile(r"\[[^\]]*\]|\([^)]*\)")  # "[Remoto]", "(Híbrido / SP)": how GitHub repos tag titles
_NOT_WORD = re.compile(r"[^a-z0-9]+")


def dedupe_key(title: str, company: str | None) -> str:
    """The title and the source's company name, reduced to plain words. Empty when the title has none."""
    words = _NOT_WORD.sub(" ", _TAGS.sub(" ", norm(title))).strip()
    if not words:
        return ""
    return f"{words}|{_NOT_WORD.sub(' ', norm(company)).strip()}"


@dataclass(frozen=True)
class Seen:
    job_id: str
    source: str
    posted_at: datetime


class DuplicateIndex:
    """Postings already stored or kept in this run, by dedupe key."""

    def __init__(self) -> None:
        self._by_key: dict[str, list[Seen]] = {}

    def add(self, *, job_id: str, source: str, title: str, company: str | None, posted_at: datetime) -> None:
        key = dedupe_key(title, company)
        if key:
            self._by_key.setdefault(key, []).append(Seen(job_id, source, posted_at))

    def original_of(self, *, source: str, title: str, company: str | None, posted_at: datetime) -> str | None:
        """The id of the same job from another source, or None when this posting is new."""
        for seen in self._by_key.get(dedupe_key(title, company), []):
            close = abs((seen.posted_at - posted_at).total_seconds()) <= DUPLICATE_WINDOW_DAYS * 86_400
            if seen.source != source and close:
                return seen.job_id
        return None
