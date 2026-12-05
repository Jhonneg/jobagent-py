"""Command line: collect and filter postings, list matches, prepare (never send) an application.

python -m jobagent run [--fixture tests/fixtures/issues.json] [--now 2026-11-27T12:00:00Z] [--notify]
python -m jobagent list [--status pass|reject|all] [--limit 20]
python -m jobagent prepare <job-id>
python -m jobagent probe <company-slug>

With DATABASE_URL set (stage 2), jobs live in Postgres instead of the JSON file:
python -m jobagent import-json [--from data/jobs.json]   copy the JSON file into the database
python -m jobagent reevaluate [--dry-run]                re-apply config.json rules, no LLM calls
python -m jobagent embed                                 embed new/changed jobs (OpenAI)
python -m jobagent search "backend node remoto"          semantic search over embedded jobs
python -m jobagent analyze                               market summary (pandas)
python -m jobagent serve [--port 8000]                   API + built dashboard on 127.0.0.1, docs at /docs
python -m jobagent chat                                  talk to the agent about your jobs (OpenAI)
python -m jobagent retrieval-check                       how well search finds the right jobs (recall@3)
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
from typing import Any

from .apply import draft_application, render_cv_html
from .dates import parse_dt, utcnow
from .embeddings import embed_jobs, make_embedder
from .http import HttpClient, UrllibClient
from .llm import make_llm
from .loaders import load_config, load_master, load_watchlist
from .models import Job, Posting
from .pipeline import process_postings, reevaluate
from .repository import JsonFileRepository, Repository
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


def open_repository(env: Mapping[str, str], data_file: Path) -> Repository:
    """Postgres when DATABASE_URL is set, otherwise the JSON file. Everything else only sees Repository."""
    url = env.get("DATABASE_URL")
    if not url:
        return JsonFileRepository(data_file)
    from .pg_repository import PostgresRepository, connect  # imported here: JSON-only use needs no database

    return PostgresRepository(connect(url))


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
    run.add_argument(
        "--notify", action="store_true", help="post new matches to Discord ($DISCORD_WEBHOOK_URL), if any"
    )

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

    imp = sub.add_parser("import-json", parents=[common], help="copy a jobs.json file into the database")
    imp.add_argument("--from", dest="source", default="data/jobs.json")

    reev = sub.add_parser("reevaluate", parents=[common], help="re-apply config.json to stored jobs (no LLM)")
    reev.add_argument("--dry-run", action="store_true", help="show what would change, save nothing")

    sub.add_parser("embed", parents=[common], help="embed new or changed jobs for semantic search")

    search = sub.add_parser("search", parents=[common], help="find jobs by meaning (needs `embed` first)")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=10)

    sub.add_parser("analyze", parents=[common], help="summary of the market in your stored postings")

    sub.add_parser("chat", parents=[common], help="ask the agent about your jobs (OpenAI; sends nothing)")

    check = sub.add_parser(
        "retrieval-check", parents=[common], help="recall@3 of semantic search, per text variant"
    )
    check.add_argument("--questions", default="tests/retrieval/questions.json")

    sub.add_parser("openapi", parents=[common], help="print the API's OpenAPI schema (the dashboard's types)")

    serve = sub.add_parser(
        "serve", parents=[common], help="start the API and dashboard on 127.0.0.1 (docs at /docs)"
    )
    serve.add_argument("--port", type=int, default=None, help="default: $PORT (set by Render) or 8000")
    serve.add_argument(
        "--host", default="127.0.0.1", help="0.0.0.0 needs APP_PASSWORD (or --insecure-no-password)"
    )
    serve.add_argument(
        "--insecure-no-password",
        action="store_true",
        help="allow a network address without APP_PASSWORD (Docker on your machine, published on 127.0.0.1)",
    )
    serve.add_argument("--web", default=None, help="built dashboard folder (default: $WEB_DIST or web/dist)")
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


def _chat(args: argparse.Namespace, env: Mapping[str, str], chat_model: Any, log: Any) -> int:
    """A terminal conversation with the agent. History lives only in this session."""
    from .agent import JobAgent, make_chat_model
    from .api import deps_from_env, tools_for

    data_file = Path(args.data or env.get("DATA_FILE") or "data/jobs.json")
    deps = deps_from_env(env, data_file=data_file, master=Path(args.master))
    model = chat_model or make_chat_model(env)
    agent = JobAgent(model, tools_for(deps, load_config(args.config).profile.stack))

    print("Ask about your jobs (empty line or Ctrl+D to quit). The agent can never send or apply.")
    history: list[Any] = []
    total = 0.0
    while True:
        try:
            question = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question.lower() in ("", "exit", "quit"):
            break
        answer, history = agent.ask(question, history)
        total += answer.cost_usd
        print(f"\nagent> {answer.text}")
        tools = ", ".join(c["name"] for c in answer.tool_calls) or "none"
        log(
            f"  [tools: {tools} | {answer.input_tokens}+{answer.output_tokens} tokens, ~US${answer.cost_usd:.4f}]"
        )
    log(f"Session cost: ~US${total:.4f}")
    return 0


def _notify(
    jobs: list[Job], *, known_before: set[str], env: Mapping[str, str], http: HttpClient, log: Any
) -> None:
    """The Discord digest after a run. A failure is only logged: the jobs are already stored and on the dashboard."""
    from .notify import digest, new_matches, send_discord

    url = env.get("DISCORD_WEBHOOK_URL")
    if not url:
        log("--notify: DISCORD_WEBHOOK_URL is not set, nothing sent.")
        return
    matches = new_matches(jobs, known_before)
    messages = digest(matches, env.get("DASHBOARD_URL"))
    if not messages:
        log("No new matches today: nothing sent.")
        return
    try:
        send_discord(url, messages, http)
        log(f"Sent the digest to Discord: {len(matches)} new matches in {len(messages)} message(s).")
    except Exception as err:  # noqa: BLE001 - a failed notification must not fail the run
        log(f"Could not send the Discord digest ({err}). The jobs are saved; see the dashboard.")


def main(
    argv: Sequence[str] | None = None,
    *,
    env: dict[str, str] | None = None,
    http: HttpClient | None = None,
    chat_model: Any = None,  # tests pass a scripted fake; real use builds gpt-4.1-mini from the env
) -> int:
    args = _parser().parse_args(argv)
    env = dict(os.environ) if env is None else env
    load_dotenv(Path(".env"), env)
    http = http or UrllibClient()
    data_file = Path(args.data or env.get("DATA_FILE") or "data/jobs.json")

    def log(message: str) -> None:
        print(message, file=sys.stderr)

    if args.command == "openapi":
        from .api import ApiDeps, create_app
        from .repository import InMemoryRepository

        # The schema depends only on the routes, not on data: an empty app is enough, no database needed.
        print(json.dumps(create_app(ApiDeps(InMemoryRepository(), Path(args.master))).openapi(), indent=1))
        return 0

    if args.command == "serve":
        from .api import serve  # FastAPI and uvicorn load only for this command

        serve(
            env,
            host=args.host,
            port=args.port or int(env.get("PORT") or 8000),
            data_file=data_file,
            master=Path(args.master),
            config=Path(args.config),
            web_dist=Path(args.web or env.get("WEB_DIST") or "web/dist"),
            allow_no_password=args.insecure_no_password,
        )
        return 0

    if args.command == "probe":
        hits, errors = probe_slug(args.slug, http)
        print(json.dumps({"hits": hits, "errors": errors}, indent=2, ensure_ascii=False))
        return 0

    repo = open_repository(env, data_file)

    if args.command == "run":
        now = parse_dt(args.now) if args.now else utcnow()
        postings = _collect(args, env, http, log)
        log(f"collected {len(postings)} postings")
        known_before = repo.ids()  # for --notify: what is new after the run
        before = len(known_before)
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
        if args.notify:
            _notify(repo.all(), known_before=known_before, env=env, http=http, log=log)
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

    if args.command == "import-json":
        if not env.get("DATABASE_URL"):
            log("import-json copies into the database: set DATABASE_URL first (see .env.example).")
            return 1
        source = JsonFileRepository(Path(args.source))
        jobs = source.all()
        for job in jobs:
            repo.put(job)  # an upsert: importing twice is harmless
        if source.last_run and repo.last_run is None:
            repo.last_run = source.last_run
        print(f"Imported {len(jobs)} jobs from {args.source}.")
        return 0

    if args.command == "reevaluate":
        changed = reevaluate(repo.all(), load_config(args.config), utcnow())
        flipped = [(a, b) for a, b in changed if a.verdict.status != b.verdict.status]
        for old, new in flipped:
            why = "; ".join(new.verdict.reasons or new.verdict.flags) or "-"
            print(f"{old.verdict.status} -> {new.verdict.status}  {new.title[:70]}\n      {why}")
        if not args.dry_run:
            for _, updated in changed:
                repo.put(updated)
            repo.save()
        verb = "would change" if args.dry_run else "changed"
        print(
            f"{len(changed)} verdicts {verb} ({len(flipped)} pass/reject flips, the rest are score updates)."
        )
        return 0

    if args.command in ("embed", "search"):
        from .pg_repository import PostgresRepository

        if not isinstance(repo, PostgresRepository):
            log(f"`{args.command}` needs the database (vectors live in pgvector): set DATABASE_URL.")
            return 1
        embedder = make_embedder(env, http)
        if args.command == "embed":
            done = embed_jobs(repo.all(), repo, embedder, now=utcnow(), log=log)
            print(
                f"Embedded {done.embedded} jobs ({done.unchanged} unchanged, skipped). "
                f"{done.tokens} tokens, about US${done.estimated_usd:.4f}."
            )
            return 0
        query_vector = embedder.embed([args.query]).vectors[0]
        for job_id, distance in repo.nearest(query_vector, args.limit):
            hit = repo.get(job_id)
            if hit:
                print(
                    f"{1 - distance:.2f}  [{hit.verdict.status} {hit.verdict.score:>3}] {hit.title[:80]}\n      {hit.url}"
                )
        return 0

    if args.command == "retrieval-check":
        from .retrieval import K, load_questions, run_check

        questions = load_questions(Path(args.questions))
        results = run_check(questions, repo.all(), make_embedder(env, http))
        print(f"recall@{K} over {len(questions)} questions\n")
        print("| embedded text | recall@3 | questions with no hit |\n|---|---|---|")
        for r in results:
            print(f"| {r.name} | {r.recall:.2f} | {len(r.misses)} |")
        for r in results:
            if r.misses:
                print(f"\nNo hit in the top {K} with '{r.name}': " + "; ".join(r.misses))
        return 0

    if args.command == "chat":
        return _chat(args, env, chat_model, log)

    if args.command == "analyze":
        from .analytics import jobs_frame, summary  # pandas is slow to import; only this command needs it

        print(summary(jobs_frame(repo.all())))
        return 0

    return 2  # unreachable: argparse enforces a known command
