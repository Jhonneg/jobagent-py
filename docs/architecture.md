# Architecture

**Status legend:** `[built]` exists in stage 1 and is tested. `[decided]` agreed with Jhonne. `[proposed]` is Claude's
design, to be confirmed with him when the stage starts. Do not treat `[proposed]` items as requirements.

## Data flow `[built]` for steps 1-6, `[proposed]` for 7-9
```
sources (GitHub issues, Greenhouse/Lever/Ashby, optional Gupy)
   -> 1 collect (Posting)            sources/*.py, injected HttpClient
   -> 2 skip already-seen ids        Repository.has
   -> 3 dev-title check, age check   prefilter.is_dev_title, config.maxAgeDays
   -> 4 free prefilter               prefilter.prefilter (stale / senior labels, senior titles)
   -> 5 LLM extraction -> Extraction extract.py (parse, coerce, validate), capped by maxLlmCallsPerRun
   -> 6 evaluate -> Verdict          filter.evaluate (hard rejects, flags, score 0-100)
   -> 7 store Job                    Repository (JSON file now, Postgres in stage 2)
   -> 8 embed posting text           OpenAI embeddings into pgvector (stage 2)
   -> 9 serve: CLI, API, dashboard, agent   (stages 3-5)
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

## Database `[proposed]`, confirm in stage 2
Keep the Pydantic models as the domain types; add separate SQLAlchemy 2.0 models and let `PostgresRepository` convert.
Tables (names and columns are a starting point):
- `jobs`: `id` text PK (e.g. `github:backend-br/vagas#123`), `source`, `url`, `title`, `company`, `labels` text[], `posted_at`, `first_seen`, `snippet`, `body`, `state` (`new|saved|dismissed`).
- `extractions`: `job_id` PK/FK, one column per `Extraction` field, `model`, `extracted_at`. Rows exist only for jobs that reached the LLM.
- `verdicts`: `job_id` PK/FK, `status`, `reasons` jsonb, `flags` jsonb, `score`, `commute`, `overlap` jsonb, `evaluated_at` (re-evaluating after a config change must be possible without new LLM calls).
- `job_embeddings`: `job_id` PK/FK, `model`, `embedding` vector(1536) for `text-embedding-3-small` (check the model's current dimension before creating the column), `text_hash` so unchanged text is never re-embedded.
- `applications`: `job_id` FK, `generated_at`, `lang`, `used_llm`, `cover`, `selection` jsonb, `warnings` jsonb.
- `source_runs`: `id`, `source`, `started_at`, `finished_at`, `fetched`, `error`, for the dashboard and for debugging flaky sources.
- Optional later: `llm_calls` (provider, model, tokens, estimated cost) to show cost guards on the dashboard.

Embedding text: title, company, extracted stack and the first ~3000 characters of the body. Embed only postings that reached
extraction (skip prefiltered ones), and embed in batches. Vector search uses cosine distance; at a few thousand rows an exact
scan is fine, so no ANN index is needed at first.

`Repository` stays the seam: the pipeline and CLI must not import SQLAlchemy. The same contract tests should run against
the in-memory, JSON and Postgres implementations. Mark Postgres tests with a pytest marker (e.g. `integration`) that needs `docker compose up db`.

## Scheduling `[decided]` simple
One daily run through `jobagent run`: host cron calling `docker compose run --rm api jobagent run`, or APScheduler inside the
API container. No Redis/Celery. Retries with `tenacity` inside the HTTP/LLM clients. Dedupe by job id (already in the pipeline).

## API `[proposed]`, FastAPI, stage 3
Bound to `127.0.0.1` (single user, local only), so no login in the first version. Add auth before ever exposing it.
- `GET /jobs?status=pass|reject|all&min_score=&mode=&state=&q=&limit=&offset=`: list, best score first.
- `GET /jobs/{id}`: job + extraction + verdict + application.
- `PATCH /jobs/{id}/state`: `new|saved|dismissed`.
- `POST /jobs/{id}/prepare`: draft CV + cover note (never sends); returns warnings from the claim check.
- `GET /jobs/{id}/cv`: the CV as HTML (print to PDF in the browser).
- `GET /search?q=`: semantic search (embed the query, filter by status/score in the same SQL query).
- `GET /stats/skills`, `GET /stats/market`: pandas-backed aggregates (see stage 2 analysis functions).
- `POST /runs` and `GET /runs`: trigger and list collection runs. `GET /health`.
Generate the OpenAPI schema from Pydantic response models. Return the same `Job` shapes the CLI uses.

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
small static server), optional `scheduler`. Data and the Postgres volume are git-ignored. Secrets come from `.env`.

## Security and privacy `[decided]` unless noted
- Never send contact details to the LLM (`build_cover_prompt` is tested for this). Treat posting text and LLM output as untrusted.
- HTML-escape all dynamic text; render only `https://` links.
- `.env`, `data/`, generated applications and `master.json` must not be committed to a public repo. Add a `master.example.json` for the public repo.
- API and database listen on localhost only.

## Cost guards `[decided]`
`maxLlmCallsPerRun`; cache extractions (never pay twice for the same posting); cheap model for extraction, better model only for drafting;
a monthly spend limit set in the provider account; embeddings only for postings that passed the free checks.
