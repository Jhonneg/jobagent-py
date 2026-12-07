"""collect -> skip seen -> dev-title check -> age check -> skip duplicates -> free prefilter -> LLM extract
-> evaluate -> store.

The order matters for cost: free checks run before any LLM call, and `max_llm_calls_per_run` caps spend.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime

from .dates import utcnow
from .dedupe import DuplicateIndex
from .extract import Llm, extract
from .filter import evaluate
from .models import Config, Job, Posting, RunStats, Verdict
from .prefilter import is_dev_title, prefilter
from .repository import Repository


def process_postings(
    postings: Iterable[Posting],
    *,
    config: Config,
    repo: Repository,
    llm: Llm | None,
    now: datetime | None = None,
    log: Callable[[str], None] = lambda _msg: None,
) -> RunStats:
    now = now or utcnow()
    stats = RunStats()
    llm_calls = 0

    # Load the stored jobs once, then check in memory. Asking the database once per posting cost
    # ~0.5 s per posting from Brazil to the US database: 1,400 postings were 13 silent minutes.
    stored = repo.all()
    known = {j.id for j in stored}
    duplicates = DuplicateIndex()  # the same job from another source (dedupe.py)
    for job in stored:
        duplicates.add(
            job_id=job.id, source=job.source, title=job.title, company=job.company, posted_at=job.posted_at
        )
    log(f"checking postings against {len(known)} stored jobs")
    for raw in postings:
        if raw.id in known:
            stats.seen += 1
            continue
        known.add(raw.id)  # the same posting twice in one run (two sources) is handled once

        # Some boards give no publish date: treat the first time we see the job as its date.
        posting = raw.model_copy(update={"posted_at": raw.posted_at or now})
        assert posting.posted_at is not None
        if not is_dev_title(posting.title):
            stats.not_dev += 1  # silent: whole company boards are mostly non-dev jobs
            continue

        if (now - posting.posted_at).total_seconds() / 86_400 > config.max_age_days:
            stats.too_old += 1
            continue

        # Before the prefilter and the LLM: a duplicate costs nothing and is not stored, so the dashboard
        # and the digest show the job once. Whichever source is collected first is kept.
        original = duplicates.original_of(
            source=posting.source, title=posting.title, company=posting.company, posted_at=posting.posted_at
        )
        if original is not None:
            stats.duplicates += 1
            log(f"duplicate of {original}: {posting.id}")
            continue
        duplicates.add(
            job_id=posting.id,
            source=posting.source,
            title=posting.title,
            company=posting.company,
            posted_at=posting.posted_at,
        )

        stats.new += 1
        base = {
            "id": posting.id,
            "source": posting.source,
            "url": posting.url,
            "title": posting.title,
            "company": posting.company,
            "labels": posting.labels,
            "posted_at": posting.posted_at,
            "snippet": posting.body[:400],
            "body": posting.body[:3000],
            "first_seen": now,
            "state": "new",
        }

        early = prefilter(posting)
        if early:
            verdict = Verdict(status="reject", reasons=[early], score=0)
            repo.put(Job(**base, extracted=None, verdict=verdict))
            stats.prefiltered += 1
            stats.rejected += 1
            continue

        if llm_calls >= config.max_llm_calls_per_run:
            stats.capped += 1  # picked up on the next run
            continue
        llm_calls += 1
        # One line per LLM call, so a slow run shows progress instead of looking frozen.
        log(f"extracting {llm_calls} (max {config.max_llm_calls_per_run}): {posting.title[:80]}")
        try:
            extraction = extract(posting, llm)
            verdict = evaluate(posting, extraction, config, now)
        except Exception as err:  # noqa: BLE001 - one bad posting must not stop the run
            stats.errors += 1  # not stored, so it is retried next run
            log(f"extract failed for {posting.id}: {err}")
            continue
        repo.put(Job(**base, extracted=extraction, verdict=verdict))
        stats.extracted += 1
        if verdict.status == "pass":
            stats.passed += 1
        else:
            stats.rejected += 1

    repo.last_run = now
    return stats


def reevaluate(jobs: Iterable[Job], config: Config, now: datetime) -> list[tuple[Job, Job]]:
    """Apply the current rules (config.json) to stored extractions again. Zero LLM calls.

    Returns (before, after) for every job whose verdict changed. Jobs rejected by the free checks have no
    extraction, so they are left as they are. Scores also move as postings age (freshness is part of the
    score), so re-running on a later day changes some scores even with the same config.
    """
    changed: list[tuple[Job, Job]] = []
    for job in jobs:
        if job.extracted is None:
            continue
        posting = Posting(
            id=job.id, source=job.source, url=job.url, title=job.title, body=job.body,
            labels=job.labels, posted_at=job.posted_at, company=job.company,
        )  # fmt: skip
        verdict = evaluate(posting, job.extracted, config, now)
        if verdict != job.verdict:
            changed.append((job, job.model_copy(update={"verdict": verdict})))
    return changed
