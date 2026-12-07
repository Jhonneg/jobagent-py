"""HTTP API over the stored jobs (FastAPI). Start it with `jobagent serve`, then open http://127.0.0.1:8000/docs.

What it does: list and filter jobs, change a job's state, draft an application (never sends anything),
render the CV, semantic search and market stats.
What it does NOT do: collect postings. Runs stay `jobagent run` (CLI/cron).

Everything an endpoint needs (storage, LLM, embedder, file paths) comes in one `ApiDeps` object given to
`create_app`. Production builds it from the environment (`deps_from_env`); tests pass in-memory fakes.

It also serves the built React dashboard (web/dist) when it exists, so one server and one port do everything
(stage 6). The Vite dev server (npm run dev) still works on its own port through CORS.

Login: when APP_PASSWORD is set (the hosted version, stage 7), every route asks for it with HTTP Basic
auth: the browser shows its own login box once, then sends the password with every request, so the
dashboard code is unchanged. Without a password it must stay local: `serve` refuses a network address
unless told it is only published locally.
MCP: when MCP_TOKEN is set, /mcp offers the read-only agent tools to an outside agent (mcp_server.py).
It needs `Authorization: Bearer <MCP_TOKEN>`, not the password, and that token opens nothing else.
Job ids contain "/" and "#" (e.g. github:backend-br/vagas#123): send "#" as %23 in URLs.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal, Protocol

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response, StreamingResponse

from .api_models import (
    ChatReply,
    ChatRequest,
    Health,
    JobSummary,
    MarketStats,
    Page,
    SearchHit,
    SkillCount,
    StateChange,
    WeekCount,
)
from .apply import draft_application, render_cv_html, select_for_job
from .embeddings import Embedder, make_embedder
from .extract import Llm
from .llm import make_llm
from .loaders import load_config, load_master
from .models import Application, Job, JobState, Mode
from .repository import InMemoryRepository, JsonFileRepository, Repository

if TYPE_CHECKING:  # only for type hints: the API imports LangChain only when the agent is enabled
    from langchain_core.messages import AnyMessage

    from .agent import JobAgent

log = logging.getLogger(__name__)


def sse(event: str, data: dict[str, Any]) -> str:
    """One Server-Sent Event. The data is JSON, so newlines inside the text cannot break the format."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


DEV_FRONTEND = "http://localhost:5173"  # the Vite dev server of the stage 5 dashboard


class VectorIndex(Protocol):
    """What search needs from storage. PostgresRepository has it; the JSON file does not."""

    def nearest(self, vector: list[float], limit: int = 10) -> list[tuple[str, float]]: ...


@dataclass
class ApiDeps:
    repo: Repository
    master_path: Path
    llm: Llm | None = None  # None: cover notes use the template (no LLM)
    embedder: Embedder | None = None  # None (or no vectors): /search answers 409
    vectors: VectorIndex | None = None
    agent: JobAgent | None = None  # None: /chat answers 409
    my_stack: list[str] = field(default_factory=list)  # config.json profile.stack, for /stats/missing-skills
    web_dist: Path | None = None  # the built dashboard (npm run build); None: API only
    password: str | None = None  # APP_PASSWORD; None: no login (local use only)
    mcp_token: str | None = None  # MCP_TOKEN; None: no /mcp endpoint


def deps_from_env(env: Mapping[str, str], *, data_file: Path, master: Path) -> ApiDeps:
    """Storage, LLM and search from the environment. The agent is added separately (see serve and chat)."""
    from .cli import open_repository  # one place decides JSON vs Postgres

    repo = open_repository(env, data_file)
    is_db = not isinstance(repo, JsonFileRepository)
    embedder: Embedder | None = None
    if is_db and (env.get("OPENAI_API_KEY") or env.get("EMBEDDING_PROVIDER") == "fake"):
        embedder = make_embedder(env)
    return ApiDeps(
        repo=repo,
        master_path=master,
        llm=make_llm(env),
        embedder=embedder,
        vectors=repo if is_db else None,  # type: ignore[arg-type]  # PostgresRepository implements nearest()
    )


def tools_for(deps: ApiDeps, my_stack: list[str]) -> list[Any]:
    """The agent's tools over the same storage, LLM and search the API uses."""
    from .agent_tools import ToolContext, build_tools

    ctx = ToolContext(deps.repo, deps.master_path, my_stack, deps.llm, deps.embedder, deps.vectors)
    return list(build_tools(ctx))


def get_deps(request: Request) -> ApiDeps:
    """FastAPI dependency: the ApiDeps given to create_app. Endpoints ask for it with `d: Deps`."""
    deps: ApiDeps = request.app.state.deps
    return deps


# Module level on purpose: with `from __future__ import annotations` FastAPI resolves type hints by name,
# so an alias defined inside create_app() would not be found.
Deps = Annotated[ApiDeps, Depends(get_deps)]


def storage_kind(repo: Repository) -> Literal["postgres", "json", "memory"]:
    if isinstance(repo, JsonFileRepository):  # check first: it is also an InMemoryRepository
        return "json"
    if isinstance(repo, InMemoryRepository):
        return "memory"
    return "postgres"


def filter_jobs(
    jobs: list[Job],
    *,
    status: Literal["pass", "reject", "all"] = "pass",
    state: JobState | None = None,
    mode: Mode | None = None,
    min_score: int = 0,
    q: str | None = None,
    sort: Literal["score", "date"] = "score",
) -> list[Job]:
    """Plain Python over all jobs: fine for a few hundred. Move it into SQL if it ever gets slow.

    sort="score": best match first (newest first among equal scores). sort="date": newest posting first.
    """
    needle = (q or "").casefold()

    def keep(j: Job) -> bool:
        company = (j.extracted.company if j.extracted else None) or j.company or ""
        return (
            (status == "all" or j.verdict.status == status)
            and (state is None or j.state == state)
            and (mode is None or (j.extracted is not None and j.extracted.mode == mode))
            and j.verdict.score >= min_score
            and (not needle or needle in j.title.casefold() or needle in company.casefold())
        )

    found = [j for j in jobs if keep(j)]
    if sort == "date":
        found.sort(key=lambda j: (-j.posted_at.timestamp(), -j.verdict.score))
    else:
        found.sort(key=lambda j: (-j.verdict.score, -j.posted_at.timestamp()))
    return found


def create_app(deps: ApiDeps) -> FastAPI:
    mcp_server = None
    if deps.mcp_token:
        from .agent_tools import ToolContext
        from .mcp_server import build_mcp_server  # the mcp package loads only when /mcp is on

        ctx = ToolContext(deps.repo, deps.master_path, deps.my_stack, deps.llm, deps.embedder, deps.vectors)
        mcp_server = build_mcp_server(ctx)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # The MCP SDK handles requests through a session manager that must run while the server runs.
        if mcp_server is None:
            yield
            return
        async with mcp_server.session_manager.run():
            yield

    app = FastAPI(
        title="job-agent API",
        description="Stored junior developer postings: filter, review, draft applications. Sends nothing.",
        version="0.3.0",
        lifespan=lifespan,
    )
    app.state.deps = deps
    if deps.password or deps.mcp_token:
        require_login(app, deps.password, deps.mcp_token)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[DEV_FRONTEND],
        allow_methods=["GET", "PATCH", "POST"],
        allow_headers=["*"],
    )

    def find(d: ApiDeps, job_id: str) -> Job:
        job = d.repo.get(job_id)
        if job is None:
            raise HTTPException(404, f"no job with id {job_id!r} (send '#' as %23)")
        return job

    @app.get("/health")
    def health(d: Deps) -> Health:
        return Health(
            status="ok",
            storage=storage_kind(d.repo),
            jobs=len(d.repo.all()),
            last_run=d.repo.last_run,
            search=d.vectors is not None and d.embedder is not None,
        )

    @app.get("/jobs")
    def list_jobs(
        d: Deps,
        status: Literal["pass", "reject", "all"] = "pass",
        state: JobState | None = None,
        mode: Mode | None = None,
        min_score: Annotated[int, Query(ge=0, le=100)] = 0,
        q: Annotated[str | None, Query(max_length=100, description="text in the title or company")] = None,
        sort: Annotated[
            Literal["score", "date"], Query(description="score: best match first; date: newest posting first")
        ] = "score",
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> Page[JobSummary]:
        found = filter_jobs(
            d.repo.all(), status=status, state=state, mode=mode, min_score=min_score, q=q, sort=sort
        )
        items = [JobSummary.from_job(j) for j in found[offset : offset + limit]]
        return Page[JobSummary](items=items, total=len(found), limit=limit, offset=offset)

    # The specific routes come before GET /jobs/{job_id:path}: a job id contains "/", so that route would
    # otherwise also match ".../cv".
    @app.get("/jobs/{job_id:path}/cv", response_class=HTMLResponse)
    def cv(d: Deps, job_id: str) -> HTMLResponse:
        """The CV for this job as HTML (print it to PDF in the browser).

        Uses the drafted application's selection when there is one, otherwise picks facts now (no LLM).
        """
        job = find(d, job_id)
        master = load_master(d.master_path)
        selection = job.application.selection if job.application else select_for_job(master, job)
        return HTMLResponse(render_cv_html(master, selection))

    @app.patch("/jobs/{job_id:path}/state")
    def change_state(d: Deps, job_id: str, change: StateChange) -> Job:
        updated = find(d, job_id).model_copy(update={"state": change.state})
        d.repo.put(updated)
        d.repo.save()
        return updated

    @app.post("/jobs/{job_id:path}/prepare")
    def prepare(d: Deps, job_id: str) -> Application:
        """Draft a cover note and pick CV facts from master.json.

        The draft is stored, never sent: read it, fix it and apply yourself.
        """
        job = find(d, job_id)
        application = draft_application(load_master(d.master_path), job, d.llm)
        d.repo.put(job.model_copy(update={"application": application}))
        d.repo.save()
        return application

    @app.get("/jobs/{job_id:path}")
    def get_job(d: Deps, job_id: str) -> Job:
        return find(d, job_id)

    @app.get("/search")
    def search(
        d: Deps,
        q: Annotated[str, Query(min_length=2, max_length=200)],
        status: Literal["pass", "reject", "all"] = "all",
        limit: Annotated[int, Query(ge=1, le=50)] = 10,
    ) -> list[SearchHit]:
        if d.vectors is None or d.embedder is None:
            raise HTTPException(
                409, "search needs the database (DATABASE_URL) and an embedder (OPENAI_API_KEY)"
            )
        vector = d.embedder.embed([q]).vectors[0]
        hits: list[SearchHit] = []
        for job_id, distance in d.vectors.nearest(vector, limit=limit * 3 if status != "all" else limit):
            job = d.repo.get(job_id)
            if job and (status == "all" or job.verdict.status == status):
                hits.append(SearchHit(similarity=round(1 - distance, 4), job=JobSummary.from_job(job)))
        return hits[:limit]

    def agent_and_history(d: ApiDeps, request: ChatRequest) -> tuple[JobAgent, str, list[AnyMessage]]:
        """Shared by /chat and /chat/stream: check the agent exists and split off the last question."""
        if d.agent is None:
            raise HTTPException(409, "the agent needs OPENAI_API_KEY")
        from langchain_core.messages import AIMessage, HumanMessage

        *earlier, last = request.messages
        if last.role != "user":
            raise HTTPException(422, "the last message must have role 'user'")
        history: list[AnyMessage] = [
            HumanMessage(m.content) if m.role == "user" else AIMessage(m.content) for m in earlier
        ]
        return d.agent, last.content, history

    @app.post("/chat")
    def chat(d: Deps, request: ChatRequest) -> ChatReply:
        """Ask the agent about the stored jobs. Send the whole conversation, the user's message last.

        The agent can search, read stats, score a job and save a draft application. It never sends anything.
        """
        agent, question, history = agent_and_history(d, request)
        answer, _ = agent.ask(question, history)
        return ChatReply.from_answer(answer)

    @app.post("/chat/stream", response_class=StreamingResponse)
    def chat_stream(d: Deps, request: ChatRequest) -> StreamingResponse:
        """Same as /chat, but the answer arrives as Server-Sent Events while the model writes it.

        Events (each `data:` is JSON): `token` {"text"}: more answer text; `tool` {"name"}: a tool is
        being called; `done`: a ChatReply, the final answer to show (it replaces the streamed text);
        `error` {"detail"}: the agent failed midway. Errors found before streaming (no agent, bad
        request) are normal 409/422 JSON responses.
        """
        agent, question, history = agent_and_history(d, request)  # raises before any byte is sent

        def events() -> Iterator[str]:
            try:
                for event in agent.stream(question, history):
                    if event.kind == "token":
                        yield sse("token", {"text": event.text})
                    elif event.kind == "tool":
                        yield sse("tool", {"name": event.text})
                    elif event.answer is not None:
                        yield sse("done", ChatReply.from_answer(event.answer).model_dump())
            except Exception as error:  # the response has started, so report the failure as an event
                log.exception("chat stream failed")
                yield sse("error", {"detail": f"the agent failed: {type(error).__name__}"})

        # A plain (sync) generator: Starlette runs it in a worker thread, like the sync endpoints.
        # no-cache and X-Accel-Buffering stop proxies (Render's included) from holding the events back.
        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/stats/skills")
    def skills(d: Deps, limit: Annotated[int, Query(ge=1, le=50)] = 15) -> list[SkillCount]:
        from .analytics import jobs_frame, top_skills  # pandas is slow to import; only stats need it

        counts = top_skills(jobs_frame(d.repo.all()), limit)
        return [SkillCount(skill=str(skill), count=int(n)) for skill, n in counts.items()]

    @app.get("/stats/missing-skills")
    def missing(d: Deps, limit: Annotated[int, Query(ge=1, le=50)] = 15) -> list[SkillCount]:
        """The most requested technologies that are not in his stack (config.json)."""
        from .analytics import jobs_frame, missing_skills

        counts = missing_skills(jobs_frame(d.repo.all()), d.my_stack, limit)
        return [SkillCount(skill=str(skill), count=int(n)) for skill, n in counts.items()]

    @app.get("/stats/market")
    def market(d: Deps) -> MarketStats:
        from .analytics import commute_bands, jobs_frame, junior_share, mode_share, postings_per_week

        df = jobs_frame(d.repo.all())
        return MarketStats(
            jobs=len(df),
            read_by_llm=int(df["extracted"].sum()),
            matches=int((df["status"] == "pass").sum()),
            junior_share=round(junior_share(df), 4),
            mode_share={str(k): round(float(v), 4) for k, v in mode_share(df).items()},
            commute_bands={str(k): int(v) for k, v in commute_bands(df).items()},
            per_week=[
                WeekCount(week=f"{w:%Y-%m-%d}", count=int(n)) for w, n in postings_per_week(df).items()
            ],
        )

    if mcp_server is not None:
        from .mcp_server import mcp_routes

        app.router.routes.extend(mcp_routes(mcp_server))  # before the dashboard's catch-all
    if deps.web_dist is not None:
        mount_dashboard(app, deps.web_dist)  # last, so every API route above wins over the catch-all
    return app


def password_matches(header: str | None, password: str) -> bool:
    """Checks an `Authorization: Basic base64(user:password)` header.

    Any user name works; only the password counts.
    """
    scheme, _, encoded = (header or "").partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        _user, _, given = base64.b64decode(encoded, validate=True).decode("utf-8").partition(":")
    except (binascii.Error, UnicodeDecodeError):
        return False
    # compare_digest takes the same time whatever the input, so timing cannot reveal the password bit by bit.
    return secrets.compare_digest(given.encode(), password.encode())


def token_matches(header: str | None, token: str) -> bool:
    """Checks an `Authorization: Bearer <token>` header (what MCP clients such as Hermes send)."""
    scheme, _, given = (header or "").partition(" ")
    return scheme.lower() == "bearer" and secrets.compare_digest(given.strip().encode(), token.encode())


def is_mcp_path(path: str) -> bool:
    from .mcp_server import MCP_PATH

    return path == MCP_PATH or path.startswith(MCP_PATH + "/")


def require_login(app: FastAPI, password: str | None, mcp_token: str | None) -> None:
    """Two separate keys, both over HTTPS only (Render provides it):
    - /mcp (when MCP_TOKEN is set) needs the MCP token and nothing else opens it;
    - every other request (API, dashboard, /docs) needs the password, when APP_PASSWORD is set.
    So a leaked MCP token cannot reach the dashboard, /chat or /prepare, and the password cannot reach /mcp.
    """

    @app.middleware("http")
    async def check(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        header = request.headers.get("authorization")
        if mcp_token and is_mcp_path(request.url.path):
            if token_matches(header, mcp_token):
                return await call_next(request)
            return PlainTextResponse(
                "MCP token required.",
                status_code=401,
                headers={"WWW-Authenticate": 'Bearer realm="job-agent"'},
            )
        if password is None or password_matches(header, password):
            return await call_next(request)
        return PlainTextResponse(
            "Password required.",
            status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="job-agent", charset="UTF-8"'},  # the browser login box
        )


def mount_dashboard(app: FastAPI, dist: Path) -> None:
    """Serve the React dashboard from the same server: one container, same origin, so no CORS needed.

    A file in web/dist (e.g. /assets/index-3f2a.js) is sent as is; any other path gets index.html, so a reload
    on /stats or /job?id=... still opens the dashboard and React Router picks the page.
    """
    root = dist.resolve()
    index = root / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    def dashboard(path: str) -> FileResponse:
        file = (root / path).resolve()
        # is_relative_to: "/../../etc/passwd" must never leave web/dist
        if path and file.is_file() and file.is_relative_to(root):
            return FileResponse(file)
        return FileResponse(index)


MIN_TOKEN_CHARS = 32  # a token guessed or typed by hand is weak; secrets.token_urlsafe(32) gives 43


def serve(
    env: Mapping[str, str],
    *,
    host: str = "127.0.0.1",
    port: int,
    data_file: Path,
    master: Path,
    config: Path,
    web_dist: Path | None = None,
    allow_no_password: bool = False,
) -> None:
    import uvicorn

    password = env.get("APP_PASSWORD") or None
    local = host in ("127.0.0.1", "localhost", "::1")
    if not (local or password or allow_no_password):
        # Fail closed: a network address without a password would put his data and OpenAI budget online.
        raise SystemExit(
            f"Refusing to listen on {host} without APP_PASSWORD. Set it, or (Docker on your own machine "
            "only, port published on 127.0.0.1) pass --insecure-no-password."
        )
    mcp_token = env.get("MCP_TOKEN") or None
    if mcp_token is not None and len(mcp_token) < MIN_TOKEN_CHARS:
        raise SystemExit(
            f"MCP_TOKEN is too short (under {MIN_TOKEN_CHARS} characters). Make one with: "
            "python -c 'import secrets; print(secrets.token_urlsafe(32))'"
        )
    deps = deps_from_env(env, data_file=data_file, master=master)
    deps.password = password
    deps.mcp_token = mcp_token
    deps.my_stack = load_config(config).profile.stack
    if web_dist is not None and (web_dist / "index.html").is_file():
        deps.web_dist = web_dist
        print(f"Dashboard: http://127.0.0.1:{port}/  (from {web_dist})")
    else:
        print("Dashboard not built (cd web && npm run build): serving the API only.")
    if mcp_token:
        print("MCP: read-only tools at /mcp (Authorization: Bearer $MCP_TOKEN).")
    if env.get("OPENAI_API_KEY"):  # without a key the API still works; only /chat answers 409
        from .agent import JobAgent, make_chat_model

        deps.agent = JobAgent(make_chat_model(env), tools_for(deps, deps.my_stack))
    # 127.0.0.1 by default: there is no login, so the API must not be reachable from the network.
    # Docker passes --host 0.0.0.0 (the container's own network); compose publishes it on 127.0.0.1 only.
    uvicorn.run(create_app(deps), host=host, port=port)
