"""Market analysis with pandas: what do the postings we collected say about the junior market?

`jobs_frame` turns stored jobs into a DataFrame (one row per job). Every other function answers one question
from that frame and is a pure function, so each can be unit-tested on a tiny hand-made frame.

A note on the sample: these are developer postings from our sources that were fresh when collected.
Postings rejected by the free checks (mostly senior titles/labels) have no extraction, so stack and work mode
are only known for the rest. Each function says which rows it uses.
"""

from __future__ import annotations

from collections.abc import Iterable

import pandas as pd

from .models import Job
from .text import norm_stack

JUNIOR_LEVELS = ("junior", "intern")


def jobs_frame(jobs: Iterable[Job]) -> pd.DataFrame:
    rows = []
    for j in jobs:
        ex = j.extracted
        rows.append(
            {
                "id": j.id,
                "source": j.source,
                "company": (ex.company if ex else None) or j.company,
                "title": j.title,
                "posted_at": j.posted_at,
                "status": j.verdict.status,
                "score": j.verdict.score,
                "commute": j.verdict.commute,
                "extracted": ex is not None,
                "mode": ex.mode if ex else None,
                "city": ex.city if ex else None,
                "seniority": ex.seniority if ex else None,
                "years_required": ex.years_required if ex else None,
                "stack": list(ex.stack) if ex else [],
            }
        )
    columns = ["id", "source", "company", "title", "posted_at", "status", "score", "commute",
               "extracted", "mode", "city", "seniority", "years_required", "stack"]  # fmt: skip
    df = pd.DataFrame(rows, columns=columns)
    df["posted_at"] = pd.to_datetime(df["posted_at"], utc=True)
    return df


def skill_counts(df: pd.DataFrame) -> pd.Series:
    """How many extracted postings ask for each technology, most common first (all of them)."""
    return df[df["extracted"]]["stack"].explode().dropna().value_counts()


def top_skills(df: pd.DataFrame, n: int = 15) -> pd.Series:
    return skill_counts(df).head(n)


def missing_skills(df: pd.DataFrame, my_stack: list[str], n: int = 15) -> pd.Series:
    """The most requested technologies that are NOT in his stack (config.json profile.stack)."""
    mine = {norm_stack(s) for s in my_stack}
    counts = skill_counts(df)
    return counts[[skill not in mine for skill in counts.index]].head(n)


def mode_share(df: pd.DataFrame) -> pd.Series:
    """Share of remote / hybrid / onsite / unknown among extracted postings (sums to 1)."""
    return df[df["extracted"]]["mode"].value_counts(normalize=True)


def junior_share(df: pd.DataFrame) -> float:
    """Share of ALL stored developer postings that are junior or internship level.

    Postings rejected by the free checks count as not junior (they were rejected for senior titles/labels).
    """
    if df.empty:
        return 0.0
    return float(df["seniority"].isin(JUNIOR_LEVELS).mean())


def commute_bands(df: pd.DataFrame) -> pd.Series:
    """Where the extracted postings are, from your home: remote, by commute time, or unknown."""
    ex = df[df["extracted"]]

    def band(row: pd.Series) -> str:
        if row["mode"] == "remote":
            return "remoto"
        if pd.isna(row["commute"]):
            return "cidade fora da tabela" if row["city"] else "local desconhecido"
        minutes = int(row["commute"])
        return "até 30 min" if minutes <= 30 else "31-60 min" if minutes <= 60 else "mais de 60 min"

    order = [
        "remoto", "até 30 min", "31-60 min", "mais de 60 min", "cidade fora da tabela", "local desconhecido",
    ]  # fmt: skip
    counts = ex.apply(band, axis=1).value_counts() if not ex.empty else pd.Series(dtype="int64")
    return counts.reindex(order, fill_value=0)


def postings_per_week(df: pd.DataFrame) -> pd.Series:
    """How many stored postings were published each week (weeks start on Monday)."""
    days = df["posted_at"].dt.tz_convert(None).dt.normalize()
    monday: pd.Series = days - pd.to_timedelta(days.dt.day_of_week, unit="D")
    return monday.value_counts().sort_index()


def summary(df: pd.DataFrame) -> str:
    """The text `jobagent analyze` prints."""
    extracted = int(df["extracted"].sum())
    lines = [
        f"{len(df)} developer postings stored, {extracted} read by the LLM, "
        f"{int((df['status'] == 'pass').sum())} match your rules.",
        f"Junior or internship level: {junior_share(df):.0%} of all stored postings.",
        "",
        "Most requested technologies (postings read by the LLM):",
        *(f"  {skill:<22} {count}" for skill, count in top_skills(df).items()),
        "",
        "Work mode (postings read by the LLM):",
        *(f"  {mode:<22} {share:.0%}" for mode, share in mode_share(df).items()),
        "",
        "Distance from home (postings read by the LLM):",
        *(f"  {band:<26} {count}" for band, count in commute_bands(df).items()),
        "",
        "Postings per week (by publish date):",
        *(f"  {week:%Y-%m-%d}  {count}" for week, count in postings_per_week(df).tail(8).items()),
    ]
    return "\n".join(lines)
