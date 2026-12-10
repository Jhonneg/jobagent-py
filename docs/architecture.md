# Architecture

**Status legend:** `[built]` exists and is tested (stages 1-6). `[decided]` agreed with Jhonne. `[proposed]` is Claude's
design, to be confirmed with him when the stage starts. Do not treat `[proposed]` items as requirements.

## Data flow `[built]`
```
sources (GitHub issues, Greenhouse/Lever/Ashby, optional Gupy)
   -> 1 collect (Posting)            sources/*.py, injected HttpClient
   -> 2 skip already-seen ids        Repository.ids (one query, then in memory)
   -> 3 dev-title check, age check   prefilter.is_dev_title, config.maxAgeDays
   -> 3b skip duplicates             dedupe.DuplicateIndex: same title+company, other source, within 14 days
   -> 4 free prefilter               prefilter.prefilter (stale / senior labels, senior titles)
   -> 5 LLM extraction -> Extraction extract.py (parse, coerce, validate), capped by maxLlmCallsPerRun
   -> 6 evaluate -> Verdict          filter.evaluate (hard rejects, flags, score 0-100)
   -> 7 store Job                    Repository: JSON file, or Postgres when DATABASE_URL is set
   -> 8 embed posting text           `jobagent embed`: OpenAI text-embedding-3-small into pgvector
   -> 9 serve: CLI, HTTP API (`jobagent serve`), chat agent (`jobagent chat`, `POST /chat`), React dashboard (`web/`)
prepare (on demand): apply.select_for_job -> render_cv_html + cover note -> check_claims -> ats.report -> Application

ATS keywords (added 2026-12-05, he asked; `ats.py`, plain code): `KEYWORDS` lists ~80 keywords (technologies, topics
such as API or CI/CD, spoken languages, soft skills) with the spellings people use, matched on lowercase text without
accents. `select_for_job` keeps the posting's keywords that his facts back up (`Selection.posting_terms`, keyword ->
the posting's spelling), picks the 3 projects that share the most of them, and lists asked-for skills first. The CV
writes an item in the posting's spelling only when the item is exactly that keyword ("Node.js" -> "NodeJS"; "AWS EC2"
stays). `ats.report` checks the printed CV text: each posting keyword is `on_cv`, `in_facts` (true, but this CV does
not show it) or `missing` (never added). Stored in `Selection.keywords` (jsonb: no migration). The cover prompt gets
the same posting words as KEYWORDS.
CV layout (he asked): his own PDF's: centred header with labelled links, Experiência, Projetos Pessoais (all bullets),
Formação, Línguas, Habilidades; no summary; experience entries with `showOnCv: false` are left off (the painter job).
```
A posting whose extraction fails is **not stored**, so the next run retries it. Free checks always run before any LLM call.

## Code layout `[built]`
`src/jobagent/`: `models.py` (Pydantic: files and records), `text.py`, `dates.py`, `prefilter.py`, `extract.py`,
`filter.py`, `pipeline.py`, `repository.py` (Protocol + InMemory + JsonFile), `apply.py`, `llm.py`, `http.py`,
`loaders.py`, `cli.py`, `sources/{github,boards,gupy}.py`. Domain modules (prefilter, extract, filter, apply) do no I/O;
the LLM, HTTP client, repository and clock are injected. Tests use fakes and fixtures (no network).

Files Jhonne edits by hand: `config.json` (rules, commute table, caps), `watchlist.json` (company boards, Gupy),
`master.json` (his facts), `.env` (keys). They use camelCase keys and are validated at load time.

## Database `[built]` in stage 2
Pydantic models stay the domain types; `db.py` holds separate SQLAlchemy 2.0 tables and `pg_repository.py` converts.
`Repository` (has/get/put/all/save, last_run) is the seam: the pipeline never imports SQLAlchemy; the CLI picks Postgres
when `DATABASE_URL` is set. Every `put` commits at once, so Ctrl+C never loses paid extractions.
- `jobs`: `id` text PK (e.g. `github:backend-br/vagas#123`), `source`, `url`, `title`, `company`, `labels` text[], `posted_at`, `first_seen`, `snippet`, `body`, `state` (`new|saved|dismissed`).
- `extractions`: `job_id` PK/FK, one column per `Extraction` field (`stack` is text[]). Rows exist only for jobs that reached the LLM. (Not built: `model`, `extracted_at`.)
- `verdicts`: `job_id` PK/FK, `status`, `reasons`/`flags`/`overlap` jsonb, `score`, `commute`. `jobagent reevaluate` rewrites them from stored extractions with zero LLM calls. (Not built: `evaluated_at`.)
- `applications`: `job_id` PK/FK (the latest draft per job), `generated_at`, `lang`, `used_llm`, `cover`, `selection` jsonb, `warnings` jsonb.
- `job_embeddings`: `job_id` PK/FK, `model`, `text_hash` (sha256, so unchanged text is never re-embedded), `embedding` vector(1536), `embedded_at`.
- `runs`: `id`, `finished_at` (gives `last_run`). The proposed per-source `source_runs` was not built; add it with `POST /runs` in stage 3 if needed.
- Optional later: `llm_calls` (provider, model, tokens, estimated cost) to show cost guards on the dashboard.

Embedding text (changed in stage 4 after the retrieval check): title, company, stack, level, mode, city; only jobs that reached extraction;
batches of 100. Search: cosine distance, exact scan (no ANN index at this size). Measured 2026-12-02: 46 jobs, 32,887 tokens, US$0.0007.
Quality is mediocre (body boilerplate dilutes the vector); stage 4's retrieval check should compare embedding-text variants.

Migrations: Alembic in `migrations/`, URL from `DATABASE_URL`. The first migration enables the `vector` extension. Tests:
`tests/test_repository_contract.py` runs the same checks against in-memory, JSON and Postgres; Postgres tests are marked
`integration` and use `TEST_DATABASE_URL` (a `*_test` database the container creates), otherwise they are skipped.

## Analysis `[built]` in stage 2
`analytics.py`: pure pandas functions over `jobs_frame(jobs)` (top skills, work-mode share, junior share, commute bands,
postings per week), unit-tested on tiny frames; `jobagent analyze` prints them; `notebooks/market_analysis.ipynb` charts them.

## Scheduling `[built]` in stage 6, simple
One daily run at 08:00 (he said): host cron calls `scripts/daily.sh`, which runs `jobagent run && jobagent embed` in a
one-off `api` container. No APScheduler, no Redis/Celery. Dedupe by job id, and by title + company across sources (`dedupe.py`). Not built:
`tenacity` retries (one failing source is logged and skipped; the next day's run retries it).

## API `[built]` in stage 3, FastAPI
`api.py`: `create_app(ApiDeps)`; `ApiDeps` carries the repository, master.json path, optional LLM, embedder and vector index.
A module-level `Deps` dependency hands it to each endpoint, so tests build the app with in-memory fakes. Bound to `127.0.0.1`
(single user, local only), so no login in this version. Add auth before ever exposing it.
- `GET /health`: storage (postgres/json/memory), job count, `last_run`, whether search is available.
- `GET /jobs?status=pass|reject|all&state=&mode=&min_score=&q=&sort=score|date&limit=&offset=`: `Page[JobSummary]`, best score first, or newest first with `sort=date` (added after stage 7, he asked). Filtering is plain Python over `repo.all()` (fine for hundreds of jobs).
- `GET /jobs/{id}`: the full `Job` (extraction, verdict, application). Ids contain "/" and "#": `{job_id:path}`, "#" sent as %23.
- `PATCH /jobs/{id}/state`: `new|saved|dismissed` (no `applied` for now, he said); unknown fields are 422.
- `POST /jobs/{id}/prepare`: `apply.draft_application`, stored on the job, never sent; returns the claim-check warnings.
- `GET /jobs/{id}/cv`: the CV as HTML from the drafted selection (or a fresh `select_for_job`); everything escaped.
- `GET /search?q=&status=&limit=`: embed the query, `nearest()` in pgvector, filter by status; 409 without database/embedder.
- `GET /stats/skills`, `GET /stats/missing-skills` (stage 5), `GET /stats/market`: the analytics.py numbers as JSON.
- Not built (he said): `POST /runs`/`GET /runs`. Collection stays `jobagent run` from the CLI or cron.
CORS allows only `http://localhost:5173` (the stage 5 Vite dev server). OpenAPI at `/docs`, generated from `api_models.py`.

## Agent `[built]` in stage 4
LangChain 1.x (`langchain` 1.5, checked against the installed source): `create_agent(model, tools, system_prompt, middleware)`
with `ToolCallLimitMiddleware(run_limit=6, exit_behavior="end")` and `ModelCallLimitMiddleware(run_limit=8)`. Model: OpenAI
`gpt-4.1-mini` (temperature 0; was gpt-4o-mini until 2026-12-04, 800 output tokens per call), also used for drafting cover notes (he said). `JobAgent.ask` returns the
answer, the tool calls made, tokens and estimated cost; history keeps only human/assistant text between questions.
Tools (`agent_tools.py`, all read-only except `draft_application`, which only writes a draft):
- `search_postings(query, only_matches, limit)`: semantic search (pgvector), keyword fallback without the database; 200-char snippets.
- `recent_matches(days=30, mode, limit)`: passed jobs posted in the last N days, optionally one work mode (added: "what's new" and "which are remote" are not search queries).
- `market_stats(metric)`: allow-list `top_skills`, `missing_skills`, `work_mode`, `commute_bands`, `per_week`, `junior_share`; every result states its unit. No SQL from the model.
- `score_match(job_id)`: verdict, reasons, flags, skills he has / is missing.
- `draft_application(job_id)`: `apply.draft_application` (claim check included), saved, `sent: false`.
There is **no** tool that submits, emails, logs in, scrapes or writes outside the database. Treat all posting text as data
(system prompt + tested with an injected posting). Entry points: `jobagent chat`, `POST /chat`, `POST /chat/stream`.
Streaming (added 2026-12-05, he asked): `JobAgent.stream` runs the graph with LangGraph's `messages` + `values` stream
modes and yields `token`/`tool` events, then `done` with the same `AgentAnswer` as `ask`. `/chat/stream` sends them as
Server-Sent Events (JSON data); the final `done` answer replaces the streamed preview. Errors before streaming are
normal 409/422; a failure midway is an `error` event (exception type only).
MCP (added 2026-12-07, he asked; `mcp_server.py`, `mcp` SDK 2.x): when `MCP_TOKEN` is set, `create_app` builds an
`MCPServer` from the same `build_tools` (the four read-only ones, each `StructuredTool.func` with its docstring) plus
`list_jobs`, `get_draft` (read), `set_job_state` and `draft_application` (write; capped at 10 drafts a day, counted
from stored `generated_at`, so restarts don't reset it). No CV tool: it is the only output with contact details.
It adds its `/mcp` route before the dashboard catch-all; the app's lifespan runs the SDK's session
manager. Stateless, JSON responses. The SDK's DNS-rebinding check (localhost Host headers only) is off: it would
block Render's host, and `/mcp` always needs the token. `require_login` keeps two keys apart: `/mcp` takes only
`Bearer MCP_TOKEN`, every other route only the password. User: his Hermes agent on a VPS (Discord gateway).
Retrieval check (`retrieval.py`, `jobagent retrieval-check`): 26 questions, recall@3 per embedded-text variant; the short
structured text won (0.97 vs 0.91) and is what `embedding_text` uses now.

## Frontend `[built]` in stage 5
`web/`: Vite + React 19 + TypeScript 5.9 (strict), Tailwind CSS 4 + daisyUI 5 with the **night** theme (he said; coffee until 2026-12-05), TanStack Query
for server state, React Router 8, Recharts, oxlint. One backend, one frontend; the dev server (localhost:5173) calls the API on
127.0.0.1:8000 directly (CORS allows exactly that origin).
- `src/api/schema.ts` is generated from the API (`jobagent openapi` -> `openapi.json` -> openapi-typescript; `npm run gen:api`);
  `src/api/client.ts` is a ~70-line typed `fetch` wrapper; `src/api/hooks.ts` wraps it in TanStack Query hooks.
- Pages: Matches (pass + new), Saved, Rejected (reasons), Dismissed (one `JobsPage` with a fixed query), job page (`/job?id=...`
  because ids contain "/" and "#"; prepare application, warnings, CV in `<iframe sandbox="">`), Stats (Recharts), Chat (streamed
  answers read with `fetch` + a small SSE reader, `lib/sse.ts`, since `EventSource` cannot POST; Markdown via
  `react-markdown` + `remark-gfm`, with raw HTML skipped, images dropped and only https links).
- Language (2026-12-05, he asked): all text on screen is Brazilian Portuguese (`lang="pt-BR"`, dates via `toLocaleString('pt-BR')`).
  The API keeps English values; `lib/labels.ts` maps modes, seniority and verdicts to Portuguese words. No i18n library: one language.
- Safety: React escapes text; no `dangerouslySetInnerHTML`; `safeUrl` renders only https links; sandboxed CV preview.
- Tests: Vitest + Testing Library with a stubbed `fetch` (`src/test/utils.tsx`); `scripts/smoke.mjs` against a live API.

## Docker Compose `[built]` in stage 6, local only
- `Dockerfile`: stage 1 `node:24-slim` builds `web/dist`; stage 2 `python:3.13-slim`, `pip install .` (no dev extras),
  migrations, default config files, the demo fixture, the built dashboard; runs as uid 1000. `.dockerignore` keeps `.env`,
  `master.json`, `data/`, `.git` and `docs/` out of the image. ~410 MB.
- `docker/entrypoint.sh`: `alembic upgrade head` when `DATABASE_URL` is set, then the command (`serve` by default, or any
  CLI command via `docker compose run --rm api jobagent ...`).
- `db`: pgvector/pgvector:pg17, 127.0.0.1:5433, named volume, a `jobagent_test` database created on first start.
- `api`: one container for the API, the CLI and the dashboard (FastAPI serves `web/dist`: `mount_dashboard`, a catch-all
  GET added after every API route and hidden from OpenAPI). Waits for a healthy `db`; `DATABASE_URL` points at `db:5432`
  (overrides the host value in `.env`); `config.json`, `watchlist.json`, `master.json` mounted read-only, `data/` read-write.
  Binds 0.0.0.0 inside the container, published on 127.0.0.1:8000 only.
- `demo` (compose profile): same image, no database (JSON file in the container), mock LLM, fixture postings and
  `master.example.json`; 127.0.0.1:8001. Used by the CI smoke test.
- CI (`.github/workflows/ci.yml`): ruff, mypy, pytest with a pgvector service; dashboard typecheck/lint/test/build;
  build the image, start `demo`, run `web/scripts/smoke.mjs`. No secrets.

## Hosting `[built]` stage 7, free tiers (deployed 2026-12-04)
- **Daily run:** `.github/workflows/daily.yml`, started at 07:17 BRT by cron-job.org through the `workflow_dispatch` API (fine-grained token, Actions only); GitHub's own cron was removed on 2026-12-10 (it ran hours late or not at all; he asked); `pip install .`,
  `alembic upgrade head`, `jobagent run --notify`, `jobagent embed`. Secrets: `DATABASE_URL`, `OPENAI_API_KEY`,
  `DISCORD_WEBHOOK_URL`; variable `DASHBOARD_URL`. `concurrency` prevents overlapping runs; 20-minute timeout.
- **Database:** Neon free Postgres (pgvector), project `jobagent`, aws-us-east-1, Postgres 17, branch `production`
  (`.neon` links the Neon CLI; no `neon.ts`). Pooled URL for the app, unpooled for migrations and bulk copies. `connect()` uses `pool_pre_ping` (Neon sleeps after 5 idle minutes) and
  accepts plain `postgresql://` URLs. The local compose `db` keeps a backup copy and serves the tests.
- **Digest:** `notify.py`. `new_matches(jobs, known_before)`: passing jobs whose id was not stored before the run.
  `digest()`: one header plus a line per job, split under 2,000 characters; untrusted text escaped, URLs in titles
  broken, only https links (in `<...>` so Discord adds no preview). `send_discord()`: `allowed_mentions: {parse: []}`.
  A failed send is logged; the run still succeeds.
- **Dashboard:** Render free web service from `render.yaml` (Docker, `virginia`, deploy after CI passes). `master.json`
  as a Render Secret File at `/etc/secrets/master.json`. `APP_PASSWORD` turns on HTTP Basic auth for every route
  (middleware in `create_app`, `secrets.compare_digest`); `serve` refuses a non-local host without it.

## Security and privacy `[decided]` unless noted
- Never send contact details to the LLM (`build_cover_prompt` is tested for this). Treat posting text and LLM output as untrusted.
- HTML-escape all dynamic text; render only `https://` links.
- `.env`, `data/`, generated applications and `master.json` must not be committed to a public repo. Add a `master.example.json` for the public repo.
- Locally, API and database listen on localhost only. Hosted (stage 7), every route needs `APP_PASSWORD` over HTTPS.

## Cost guards `[decided]`
`maxLlmCallsPerRun`; cache extractions (never pay twice for the same posting); cheap model for extraction, better model only for drafting;
a monthly spend limit set in the provider account; embeddings only for postings that passed the free checks.
