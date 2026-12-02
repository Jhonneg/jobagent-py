"""Hard rules (reject) + soft signals (flags, score). Pure functions: easy to test and to tune."""

from __future__ import annotations

import math
from datetime import datetime

from .models import Config, Extraction, Posting, Verdict
from .text import norm, norm_stack

BRAZIL_OK = [
    "brasil", "brazil", "latam", "latin america", "worldwide", "anywhere", "global", "americas",
    "south america", "america do sul",
]  # fmt: skip


def lookup_commute(city: str, table: dict[str, int | str]) -> int | None:
    """Minutes from home to `city`. Longest key wins, accents and case ignored. None = not in the table."""
    c = norm(city)
    keys = sorted((k for k in table if not k.startswith("_")), key=len, reverse=True)
    for key in keys:
        if c == key or key in c:
            return int(table[key])
    return None


def _round_half_up(x: float) -> int:
    return math.floor(x + 0.5)  # Python's round() rounds halves to even; the v0 scores did not


def evaluate(posting: Posting, ex: Extraction, config: Config, now: datetime) -> Verdict:
    pr = config.profile
    reasons: list[str] = []
    flags: list[str] = []

    if not ex.is_developer_role:
        reasons.append("not a software developer role")
    if ex.seniority in ("mid", "senior"):
        reasons.append(f"seniority: {ex.seniority}")
    if ex.years_required is not None and ex.years_required > pr.max_years_required:
        reasons.append(f"asks {ex.years_required:g}+ years (your max: {pr.max_years_required:g})")
    if ex.seniority == "unknown" and ex.years_required is None:
        flags.append("seniority not stated")

    mine = {norm_stack(s) for s in pr.stack}
    overlap = [s for s in ex.stack if s in mine]
    if ex.stack and len(overlap) < pr.min_stack_overlap:
        reasons.append(f"no overlap with your stack (asks: {', '.join(ex.stack[:6])})")

    commute: int | None = None
    if ex.mode == "remote":
        flags.append("remote")
        if ex.remote_region and not any(k in norm(ex.remote_region) for k in BRAZIL_OK):
            reasons.append(f"remote, but restricted to: {ex.remote_region}")
    elif not ex.city:
        flags.append("location unclear: check before applying")
    else:
        commute = lookup_commute(ex.city, pr.commute_minutes_from_home)
        if commute is None:
            reasons.append(f'"{ex.city}" is not in your commute table (assumed too far)')
        elif commute > pr.max_commute_minutes + pr.borderline_minutes:
            reasons.append(f"~{commute} min from home (limit {pr.max_commute_minutes})")
        elif commute > pr.max_commute_minutes:
            flags.append(f"commute ~{commute} min: borderline")
        if ex.mode == "unknown":
            flags.append("work model not stated")

    if ex.degree_required and pr.degree_finishing:
        flags.append("asks for a degree (you finish Dec 2026)")
    if ex.english_level in ("advanced", "fluent"):
        flags.append("needs advanced English (a plus for you)")

    # Score 0-100: stack fit (60), junior-friendliness (25) and freshness (15)
    stack_fit = len(overlap) / len(ex.stack) if ex.stack else 0.4
    level = 25 if ex.seniority in ("junior", "intern") else 10 if ex.seniority == "unknown" else 0
    posted_at = posting.posted_at or now
    age_days = (now - posted_at).total_seconds() / 86_400
    fresh = 15 if age_days <= 2 else 8 if age_days <= 7 else 0
    score = min(100, _round_half_up(stack_fit * 60 + level + fresh))

    return Verdict(
        status="reject" if reasons else "pass",
        reasons=reasons,
        flags=flags,
        score=score,
        commute=commute,
        overlap=overlap,
    )
