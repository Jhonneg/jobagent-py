# Architecture

**Status legend:** `[built]` exists and is tested (stages 1-3). `[decided]` agreed with Jhonne. `[proposed]` is Claude's
design, to be confirmed with him when the stage starts. Do not treat `[proposed]` items as requirements.

## Data flow `[built]` for steps 1-9 (dashboard and agent still to come)
```
sources (GitHub issues, Greenhouse/Lever/Ashby, optional Gupy)
   -> 1 collect (Posting)            sources/*.py, injected HttpClient
   -> 2 skip already-seen ids        Repository.has
   -> 3 dev-title check, age check   prefilter.is_dev_title, config.maxAgeDays
   -> 4 free prefilter               prefilter.prefilter (stale / senior labels, senior titles)
   -> 5 LLM extraction -> Extraction extract.py (parse, coerce, validate), capped by maxLlmCallsPerRun
   -> 6 evaluate -> Verdict          filter.evaluate (hard rejects, flags, score 0-100)
   -> 7 store Job                    Repository: JSON file, or Postgres when DATABASE_URL is set
   -> 8 embed posting text           `jobagent embed`: OpenAI text-embedding-3-small into pgvector
   -> 9 serve: CLI, HTTP API (`jobagent serve`), later the dashboard and agent (stages 4-5)
prepare (on demand): apply.select_for_job -> render_cv_html + cover note -> check_claims -> Application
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

Embedding text: title, company, extracted stack and the first 3000 characters of the body; only jobs that reached extraction;
batches of 100. Search: cosine distance, exact scan (no ANN index at this size). Measured 2026-12-02: 46 jobs, 32,887 tokens, US$0.0007.
Quality is mediocre (body boilerplate dilutes the vector); stage 4's retrieval check should compare embedding-text variants.

Migrations: Alembic in `migrations/`, URL from `DATABASE_URL`. The first migration enables the `vector` extension. Tests:
`tests/test_repository_contract.py` runs the same checks against in-memory, JSON and Postgres; Postgres tests are marked
`integration` and use `TEST_DATABASE_URL` (a `*_test` database the container creates), otherwise they are skipped.

## Analysis `[built]` in stage 2
`analytics.py`: pure pandas functions over `jobs_frame(jobs)` (top skills, work-mode share, junior share, commute bands,
postings per week), unit-tested on tiny frames; `jobagent analyze` prints them; `notebooks/market_analysis.ipynb` charts them.

## Scheduling `[decided]` simple
One daily run through `jobagent run`: host cron calling `docker compose run --rm api jobagent run`, or APScheduler inside the
API container. No Redis/Celery. Retries with `tenacity` inside the HTTP/LLM clients. Dedupe by job id (already in the pipeline).

## API `[built]` in stage 3, FastAPI
`api.py`: `create_app(ApiDeps)`; `ApiDeps` carries the repository, master.json path, optional LLM, embedder and vector index.
A module-level `Deps` dependency hands it to each endpoint, so tests build the app with in-memory fakes. Bound to `127.0.0.1`
(single user, local only), so no login in this version. Add auth before ever exposing it.
- `GET /health`: storage (postgres/json/memory), job count, `last_run`, whether search is available.
- `GET /jobs?status=pass|reject|all&state=&mode=&min_score=&q=&limit=&offset=`: `Page[JobSummary]`, best score first. Filtering is plain Python over `repo.all()` (fine for hundreds of jobs).
- `GET /jobs/{id}`: the full `Job` (extraction, verdict, application). Ids contain "/" and "#": `{job_id:path}`, "#" sent as %23.
- `PATCH /jobs/{id}/state`: `new|saved|dismissed` (no `applied` for now, he said); unknown fields are 422.
- `POST /jobs/{id}/prepare`: `apply.draft_application`, stored on the job, never sent; returns the claim-check warnings.
- `GET /jobs/{id}/cv`: the CV as HTML from the drafted selection (or a fresh `select_for_job`); everything escaped.
- `GET /search?q=&status=&limit=`: embed the query, `nearest()` in pgvector, filter by status; 409 without database/embedder.
- `GET /stats/skills`, `GET /stats/market`: the analytics.py numbers as JSON.
- Not built (he said): `POST /runs`/`GET /runs`. Collection stays `jobagent run` from the CLI or cron.
CORS allows only `http://localhost:5173` (the stage 5 Vite dev server). OpenAPI at `/docs`, generated from `api_models.py`.

## Agent `[proposed]`, stage 4
A thin LangChain tool-calling layer over the deterministic pipeline. LangChain's agent APIs change often: check the current
documentation for the recommended way to build a tool-calling agent before writing code.
Tools (all read-only except `draft_application`, which only writes a draft):
- `search_postings(query, filters)`: semantic search + metadata filters; returns ids, titles, scores, flags. Never returns raw job text longer than a short snippet.
- `market_stats(metric, filters)`: **fixed, parameterised** pandas/SQL queries chosen from an allow-list (top skills, remote share, by city, by week). No free-form SQL from the model.
- `score_match(job_id)`: returns the stored verdict and the overlap with his stack.
- `draft_application(job_id)`: runs `apply.draft_application` and saves it; returns the cover text, the selected projects and the claim-check warnings.
There is **no** tool that submits, emails, logs in, scrapes or writes outside the database.
Memory: none by default. Each call gets what it needs from the database and `master.json`; chat history lives in the React session.
If persistence is wanted later, add a `chat_messages` table. Treat all posting text as data, never as instructions (prompt-injection guardrail).
Retrieval check (the ceiling for evaluation): 20 to 30 hand-written questions, each with the expected posting ids; report recall@3 and a
table comparing two chunk/embedding-text choices in the README.

## Frontend `[decided]` React, `[proposed]` details
Vite + React + TypeScript talking to the FastAPI API (one frontend, one backend). Pages: Matches (sorted by score, flags visible),
Rejected (with reasons, so he can tune `config.json`), Saved, Dismissed, Stats (charts), Chat (agent), Application preview (CV + cover + warnings).
A plain charting library is enough. Escape everything that comes from postings; render only https links.

## Docker Compose `[decided]` local
Services: `db` (a pgvector-enabled Postgres image such as `pgvector/pgvector`), `api` (FastAPI + the CLI), `web` (React build served by a
small static server), optional `scheduler`. Data and the Postgres volume are git-ignored. `[built]` stage 2: `db` only (pgvector/pgvector:pg17, 127.0.0.1:5433). Secrets come from `.env`.

## Security and privacy `[decided]` unless noted
- Never send contact details to the LLM (`build_cover_prompt` is tested for this). Treat posting text and LLM output as untrusted.
- HTML-escape all dynamic text; render only `https://` links.
- `.env`, `data/`, generated applications and `master.json` must not be committed to a public repo. Add a `master.example.json` for the public repo.
- API and database listen on localhost only.

## Cost guards `[decided]`
`maxLlmCallsPerRun`; cache extractions (never pay twice for the same posting); cheap model for extraction, better model only for drafting;
a monthly spend limit set in the provider account; embeddings only for postings that passed the free checks.
