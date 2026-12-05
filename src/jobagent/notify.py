"""The daily Discord digest: after a run, one message listing the new matches. No AI: plain formatting.

How it works: a Discord channel webhook is a secret URL; POSTing {"content": "..."} to it shows a message in
that channel (Channel settings -> Integrations -> Webhooks). No bot, no login, no new dependency.

Posting text is untrusted, so a title can never ping anyone (`allowed_mentions` is empty), break the
formatting (markdown is escaped) or smuggle a link (only https:// URLs are shown).
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping

from .http import HttpClient
from .models import Job

DISCORD_LIMIT = 2000  # characters per message (Discord's limit)
# The digest is written in Portuguese, like the dashboard. Work modes are stored in English.
MODE_PT = {"remote": "remoto", "hybrid": "híbrido", "onsite": "presencial"}
_MARKDOWN = re.compile(r"([\\*_~`|>\[\]<@])")  # characters Discord reads as formatting, links or mentions


def new_matches(jobs: Iterable[Job], known_before: Collection[str]) -> list[Job]:
    """Passing jobs that this run added: ids that were not stored before it started. (Comparing ids, not
    timestamps, so a clock difference or a re-run can never announce the same job twice.)"""
    found = [j for j in jobs if j.verdict.status == "pass" and j.id not in known_before]
    return sorted(found, key=lambda j: (-j.verdict.score, -j.posted_at.timestamp()))


def plain(text: str, limit: int = 90) -> str:
    """One safe line of untrusted text: no newlines, Discord markdown escaped, shortened."""
    line = " ".join(text.split()).replace("://", ": //")  # a URL inside a title must not become a link
    if len(line) > limit:
        line = line[: limit - 1] + "…"
    return _MARKDOWN.sub(r"\\\1", line)


def job_line(job: Job) -> str:
    """'**82** Junior Backend Developer · Acme · híbrido, São Paulo' and the link on the next line."""
    ex = job.extracted
    company = (ex.company if ex else None) or job.company
    place = (MODE_PT.get(ex.mode), ex.city) if ex else (None, None)
    where = ", ".join(x for x in place if x)
    details = " · ".join(plain(x, 40) for x in (company, where) if x)
    line = f"**{job.verdict.score}** {plain(job.title)}" + (f" · {details}" if details else "")
    # <...> stops Discord from adding a big preview card for every link. Only https links are shown.
    if job.url.startswith("https://") and len(job.url) <= 300 and not re.search(r"[\s<>]", job.url):
        line += f"\n<{job.url}>"
    return line


def digest(jobs: list[Job], dashboard_url: str | None = None) -> list[str]:
    """The messages to send: a header, then one entry per job, split to fit Discord's limit.

    No jobs, no messages: an empty day sends nothing.
    """
    if not jobs:
        return []
    count = "1 vaga nova compatível" if len(jobs) == 1 else f"{len(jobs)} vagas novas compatíveis"
    header = f"**{count}** na busca de hoje"
    if dashboard_url:
        header += f" · painel: <{dashboard_url}>"
    messages: list[str] = []
    current = header
    for job in jobs:
        entry = job_line(job)
        if len(current) + 2 + len(entry) > DISCORD_LIMIT:
            messages.append(current)
            current = entry
        else:
            current += "\n\n" + entry
    messages.append(current)
    return messages


def send_discord(webhook_url: str, messages: list[str], http: HttpClient) -> None:
    """POST each message to the webhook. Raises on the first failure (the caller decides what that means)."""
    headers: Mapping[str, str] = {
        "content-type": "application/json",
        "user-agent": "jobagent-digest/0.1",  # Discord's edge may refuse Python's default user agent
    }
    for message in messages:
        # parse: [] -> no @everyone, @here, user or role mention in the text can ping anyone.
        res = http.post(webhook_url, headers, {"content": message, "allowed_mentions": {"parse": []}})
        if not res.ok:
            raise RuntimeError(f"Discord HTTP {res.status}: {res.text[:200]}")
