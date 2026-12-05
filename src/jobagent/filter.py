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

# Reasons and flags are shown to him in the dashboard and the digest, so they are written in Portuguese.
SENIORITY_PT = {
    "intern": "estágio", "junior": "júnior", "mid": "pleno", "senior": "sênior", "unknown": "não informada",
}  # fmt: skip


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
        reasons.append("não é vaga de desenvolvimento de software")
    if ex.seniority in ("mid", "senior"):
        reasons.append(f"senioridade: {SENIORITY_PT[ex.seniority]}")
    if ex.years_required is not None and ex.years_required > pr.max_years_required:
        reasons.append(f"pede {ex.years_required:g}+ anos (seu máximo: {pr.max_years_required:g})")
    if ex.seniority == "unknown" and ex.years_required is None:
        flags.append("senioridade não informada")

    mine = {norm_stack(s) for s in pr.stack}
    overlap = [s for s in ex.stack if s in mine]
    if ex.stack and len(overlap) < pr.min_stack_overlap:
        reasons.append(f"nenhuma tecnologia em comum com a sua (pede: {', '.join(ex.stack[:6])})")

    commute: int | None = None
    if ex.mode == "remote":
        flags.append("remoto")
        if ex.remote_region and not any(k in norm(ex.remote_region) for k in BRAZIL_OK):
            reasons.append(f"remoto, mas só para: {ex.remote_region}")
    elif not ex.city:
        flags.append("local incerto: confira antes de se candidatar")
    else:
        commute = lookup_commute(ex.city, pr.commute_minutes_from_home)
        if commute is None:
            reasons.append(f'"{ex.city}" não está na sua tabela de deslocamento (considerada longe demais)')
        elif commute > pr.max_commute_minutes + pr.borderline_minutes:
            reasons.append(f"~{commute} min de casa (limite {pr.max_commute_minutes})")
        elif commute > pr.max_commute_minutes:
            flags.append(f"deslocamento ~{commute} min: no limite")
        if ex.mode == "unknown":
            flags.append("modelo de trabalho não informado")

    if ex.degree_required and pr.degree_finishing:
        flags.append("pede diploma (você se forma em dez/2026)")
    if ex.english_level in ("advanced", "fluent"):
        flags.append("pede inglês avançado (ponto a seu favor)")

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
