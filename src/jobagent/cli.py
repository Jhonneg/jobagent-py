"""Command line: collect and filter postings, list matches, prepare (never send) an application.

python -m jobagent run [--fixture tests/fixtures/issues.json] [--now 2026-11-27T12:00:00Z]
python -m jobagent list [--status pass|reject|all] [--limit 20]
python -m jobagent prepare <job-id>
python -m jobagent probe <company-slug>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path

from .apply import draft_application, render_cv_html
from .dates import parse_dt, utcnow
from .http import HttpClient, UrllibClient
from .llm import make_llm
from .loaders import load_config, load_master, load_watchlist
from .models import Job, Posting
from .pipeline import process_postings
from .repository import JsonFileRepository
from .sources.boards import fetch_board, probe_slug
from .sources.github import fetch_issues, to_posting
from .sources.gupy import fetch_gupy


def load_dotenv(path: Path, env: dict[str, str]) -> None:
    """Tiny .env reader (KEY=value lines). Real environment variables win over the file."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.split(" #")[0].strip().strip("\"'")
        if value:
            env.setdefault(key.strip(), value)


def date_label(job: Job, now: datetime) -> str:
    """How fresh a job is, saying what the date really means (boards differ)."""
    days = max(0, (now.date() - job.posted_at.date()).days)  # calendar days, not 24h periods
    age = "today" if days == 0 else f"{days}d ago"
    if job.posted_at == job.first_seen:
        kind = "first seen"  # the board gave no date, so the pipeline used the day we found it
    elif job.source.startswith("greenhouse:"):
        kind = "updated"  # Greenhouse only gives "last updated", not the original posting date
    else:
        kind = "posted"
    return f"{kind} {job.posted_at:%Y-%m-%d} ({age})"


def date_range(postings: Sequence[Posting]) -> str:
    """'newest 2026-12-01, oldest 2026-10-03' for a source's postings, for the run log."""
    dates = sorted(p.posted_at for p in postings if p.posted_at)
    if not dates:
        return "no dates"
    return f"newest {dates[-1]:%Y-%m-%d}, oldest {dates[0]:%Y-%m-%d}"


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default="config.json")
    common.add_argument("--master", default="master.json")
    common.add_argument("--watchlist", default="watchlist.json")
    common.add_argument("--data", default=None, help="jobs file (default: $DATA_FILE or data/jobs.json)")

    parser = argparse.ArgumentParser(
        prog="jobagent", description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", parents=[common], help="collect, extract, filter and store postings")
    run.add_argument("--fixture", help="read postings from a GitHub-issues JSON file instead of the network")
    run.add_argument("--now", help="pretend it is this ISO date (for fixtures only)")

    lst = sub.add_parser("list", parents=[common], help="show stored jobs, best score first")
    lst.add_argument("--status", choices=["pass", "reject", "all"], default="pass")
    lst.add_argument("--limit", type=int, default=20)

    prep = sub.add_parser(
        "prepare", parents=[common], help="draft a CV + cover note for one job (sends nothing)"
    )
    prep.add_argument("job_id")
    prep.add_argument("--out", default="data/applications")

    probe = sub.add_parser("probe", parents=[common], help="which job board hosts this company slug?")
    probe.add_argument("slug")
    return parser


def _collect(args: argparse.Namespace, env: Mapping[str, str], http: HttpClient, log) -> list[Posting]:  # type: ignore[no-untyped-def]
    config = load_config(args.config)
    if args.fixture:
        issues = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
        return [to_posting("fixture/vagas", i) for i in issues]

    postings: list[Posting] = []
    for src in config.sources:
        try:
            got = fetch_issues(
                src.repo, http, labels=src.labels, max_pages=config.max_pages, token=env.get("GITHUB_TOKEN")
            )
            log(f"{src.repo}: {len(got)} open postings ({date_range(got)})")
            postings += got
        except Exception as err:  # noqa: BLE001 - one broken source must not stop the others
            log(f"{src.repo}: skipped ({err})")

    if Path(args.watchlist).exists():
        watch = load_watchlist(args.watchlist)
        for company in watch.companies:
            try:
                got = fetch_board(company, http)
                log(f"{company.platform}:{company.slug}: {len(got)} open postings ({date_range(got)})")
                postings += got
            except Exception as err:  # noqa: BLE001
                log(f"{company.platform}:{company.slug}: skipped ({err})")
        if watch.gupy.enabled:
            try:
                got = fetch_gupy(
                    http,
                    terms=watch.gupy.terms,
                    cities=watch.gupy.cities or [None],
                    state=watch.gupy.state,
                    max_pages=watch.gupy.max_pages,
                )
                log(f"gupy: {len(got)} postings ({date_range(got)})")
                postings += got
            except Exception as err:  # noqa: BLE001
                log(f"gupy: skipped ({err})")
    return postings


def main(
    argv: Sequence[str] | None = None,
    *,
    env: dict[str, str] | None = None,
    http: HttpClient | None = None,
) -> int:
    args = _parser().parse_args(argv)
    env = dict(os.environ) if env is None else env
    load_dotenv(Path(".env"), env)
    http = http or UrllibClient()
    data_file = Path(args.data or env.get("DATA_FILE") or "data/jobs.json")

    def log(message: str) -> None:
        print(message, file=sys.stderr)

    if args.command == "probe":
        hits, errors = probe_slug(args.slug, http)
        print(json.dumps({"hits": hits, "errors": errors}, indent=2, ensure_ascii=False))
        return 0

    repo = JsonFileRepository(data_file)

    if args.command == "run":
        now = parse_dt(args.now) if args.now else utcnow()
        postings = _collect(args, env, http, log)
        before = len(repo.all())
        try:
            stats = process_postings(
                postings,
                config=load_config(args.config),
                repo=repo,
                llm=make_llm(env, json_mode=True),
                now=now,
                log=log,
            )
        except KeyboardInterrupt:
            # Ctrl+C: keep the jobs already extracted (and paid for); the next run picks up the rest.
            repo.save()
            log(f"\nInterrupted. Saved {len(repo.all()) - before} new jobs; run again to continue.")
            return 130
        repo.save()
        print(stats.model_dump_json())
        return 0

    if args.command == "list":
        jobs = [j for j in repo.all() if args.status == "all" or j.verdict.status == args.status]
        jobs.sort(key=lambda j: (-j.verdict.score, -j.posted_at.timestamp()))
        now = utcnow()
        for job in jobs[: args.limit]:
            notes = job.verdict.flags if job.verdict.status == "pass" else job.verdict.reasons
            print(
                f"[{job.verdict.score:>3}] {job.title}\n      {date_label(job, now)}\n      {job.url}\n"
                f"      {'; '.join(notes) or '-'}\n      id: {job.id}"
            )
        print(f"\n{min(len(jobs), args.limit)} of {len(jobs)} shown", file=sys.stderr)
        return 0

    if args.command == "prepare":
        stored = repo.get(args.job_id)
        if stored is None:
            log(f"no job with id {args.job_id!r}. Use `jobagent list` to see ids.")
            return 1
        master = load_master(args.master)
        application = draft_application(master, stored, make_llm(env))
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stored.id)
        (out / f"{stem}.cover.txt").write_text(application.cover + "\n", encoding="utf-8")
        (out / f"{stem}.cv.html").write_text(render_cv_html(master, application.selection), encoding="utf-8")
        repo.put(stored.model_copy(update={"application": application}))
        repo.save()
        print(f"Wrote {out / (stem + '.cover.txt')} and {out / (stem + '.cv.html')}")
        print("Nothing was sent anywhere. Read both, fix anything wrong, and apply yourself.")
        for warning in application.warnings:
            print(f"WARNING: {warning}")
        return 0

    return 2  # unreachable: argparse enforces a known command
