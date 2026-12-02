# Stages

Every stage must end with something Jhonne can run. After each stage follow the **End-of-stage protocol** in `CLAUDE.md`:
run the checks, update the "Current state" section and this file, write the next stage's plan, and **stop** for his review.
Definition of done for every stage: `pytest`, `ruff check .`, `ruff format --check .`, `mypy src` pass; the README says how to
run what was added; no new dependency without a stated reason; behaviour changes have tests.

Open questions marked **(ask)** should be asked in Claude Code at the start of the stage, and the answers recorded in
`docs/context.md`.

---
## Stage 1: DONE. Tested core and CLI
Ported from the JavaScript v0 with identical behaviour on the fixture. 34 tests. CLI: `run`, `list`, `prepare`, `probe`.
Known gap: live GitHub / Greenhouse / Lever / Ashby calls were never run against the real services (the sandbox had no network).
First thing to do on his machine: run `python -m jobagent run` for real, fix whatever breaks, and add a test for each fix.
**Done 2026-12-02 (mock LLM):** GitHub, Greenhouse and Ashby verified live; the hyphenated "Full-stack" title bug fixed with a test. Lever verified live too. Still to verify: one run with a real LLM key.

---
## Stage 2: DONE (2026-12-02). PostgreSQL + pgvector, embeddings, first analysis
**He can run:** `docker compose up -d db`, `alembic upgrade head`, `jobagent import-json`, `jobagent run | reevaluate | embed |
search | analyze`, and `jupyter lab notebooks/market_analysis.ipynb`. Details in the README.
Built: compose file (pgvector/pgvector:pg17 on 127.0.0.1:5433, a `jobagent_test` database for tests), `db.py` tables, one
reviewed Alembic migration, `PostgresRepository` (+ embedding store and nearest-neighbour search), `embeddings.py` (OpenAI +
offline fake, hash-based skip, batches of 100), `reevaluate` (no LLM), `analytics.py` + notebook. Tests: repository contract
tests over in-memory / JSON / Postgres, embed idempotency and batching, reevaluate, analytics, CLI flows. 64 tests (57 offline).
**Answered 2026-12-02:** Docker 29.9 + Compose 5.6, Python 3.13.9; `text-embedding-3-small`; all dependencies OK
(plus dev-only `matplotlib` for the notebook charts and `pandas-stubs` for mypy). Port 5432 was taken, so the db uses 5433.
**Learned:** most extracted jobs are in São Paulo city, rated ~75 min in the commute table (a guess) - that one number decides
most verdicts. Search quality is mediocre on 46 jobs (body boilerplate dilutes vectors): measure it in stage 4.

---
## Stage 3: DONE (2026-12-02). FastAPI
**He can run:** `docker compose up -d db`, `jobagent serve`, then open http://127.0.0.1:8000/docs. README section "HTTP API".
Built: `api.py` (`create_app(ApiDeps)`, module-level `Deps` dependency, `filter_jobs`, `storage_kind`), `api_models.py`
(`JobSummary`, `Page[T]`, `StateChange`, `SearchHit`, `Health`, stats shapes), `jobagent serve` (127.0.0.1 only).
Endpoints: `/health`, `/jobs`, `/jobs/{id}`, `PATCH /jobs/{id}/state`, `POST /jobs/{id}/prepare`, `/jobs/{id}/cv`, `/search`,
`/stats/skills`, `/stats/market`. No `POST /runs` and no `applied` state (he said). CORS: `http://localhost:5173` only.
Tests: `tests/test_api.py` (16: every endpoint, filters, paging, 404/409/422, state persistence, prepare never leaks contact
details and flags invented claims, CV stays inert against `<script>` in posting text, CORS, OpenAPI, Postgres + search).
80 tests in total (72 offline). Verified against his real data: 183 jobs, search and stats from Postgres.
**Answered 2026-12-02:** runs stay CLI-only; no `applied` state; fastapi, uvicorn, httpx OK (dev `httpx` swapped for
`httpx2`, which Starlette 1.x asks for; same role).
**Learned:** job ids need `{job_id:path}` routes and `%23` for "#"; FastAPI dependency aliases must be module-level when
annotations are postponed.

---
## Stage 4: DONE (2026-12-02). LangChain agent + small retrieval check
**He can run:** `jobagent chat` (terminal), `POST /chat` (API), `jobagent retrieval-check`. README section "Chat agent".
Built: `agent.py` (`create_agent` from LangChain 1.5, checked against the installed source; tool-call limit 6, model-call
limit 8, 800 output tokens per call; tokens and cost per answer), `agent_tools.py` (five tools: `search_postings`,
`recent_matches` (added: "what's new" is not a search), `market_stats` allow-list incl. `missing_skills`, `score_match`,
`draft_application`), `retrieval.py` + `tests/retrieval/questions.json` (26 questions drafted by Claude for him to review).
Real use (gpt-4o-mini, his data): "what's new that fits me?" and "which skill am I missing most?" answered for ~US$0.0003
each. First run exposed unlabelled tool numbers (a count reported as a %, and "missing AWS" although he has it): fixed.
Retrieval: recall@3 0.97 (short structured text) vs 0.91 (with 3000 chars of body) -> `embedding_text` switched to the
short text and his jobs re-embedded (15x fewer tokens). Tests: `tests/test_agent.py` (13, scripted fake model). 93 in total.
**Answered 2026-12-02:** gpt-4o-mini for the agent and drafting; langchain + langchain-openai; Claude drafts the
questions; budget US$5/month.

---
## Stage 5: React dashboard (PLAN, questions answered 2026-12-02)
**He can run:** `jobagent serve` in one terminal and `npm run dev` in `web/` in another, then open http://localhost:5173.

Steps, in order:
1. `web/`: Vite + React + TypeScript (Node 24 and npm 11 are installed on his machine). Strict TypeScript, ESLint.
2. Typed API client: generate types from the API's OpenAPI schema (`openapi-typescript`, a dev tool) into
   `web/src/api/schema.ts`, plus a ~50-line `fetch` wrapper. Regenerate with `npm run gen:api` when the API changes.
   Server state with TanStack Query (caching, loading and error states, refetch after a mutation).
3. Pages (React Router):
   - **Matches**: passed jobs, best first; score, flags, mode, city, date; filters (mode, min score, text); Save / Dismiss.
   - **Rejected**: with reasons, so he sees what to tune in `config.json`.
   - **Saved** and **Dismissed**: the same list filtered by state; move a job back to "new".
   - **Job detail**: extraction, verdict, link to the posting; "Prepare application" -> cover note + warnings
     highlighted + CV preview (an `<iframe sandbox>` of `/jobs/{id}/cv`). This is the "approval queue": drafts he reviews.
   - **Stats**: top skills, missing skills, work mode, commute bands, postings per week (from `/stats/*`).
   - **Chat**: a conversation with the agent via `POST /chat`; shows which tools were used and the cost of each answer.
4. Safety in the UI: React escapes text by default; no `dangerouslySetInnerHTML`; links only if they start with
   `https://`; the CV in a sandboxed iframe (no scripts).
5. API additions if needed (small, tested): `GET /stats/missing-skills` (reuse the agent tool's logic) so the Stats page
   can show it.

**Tests:** Vitest + React Testing Library with a mocked API: the list renders flags and reasons; Dismiss updates the
state and the job leaves Matches; warnings are visible after Prepare; non-https links are not rendered; chat shows the
tools used. One smoke test (`npm run test:smoke`) against a running `jobagent serve` with the fixture data.
**Done when:** Python checks + `npm run lint`, `npm run typecheck`, `npm test` pass; README section "Dashboard" with a
screenshot; he can use every page against his real data.

**Answered 2026-12-02 (he said):** Recharts for charts; no per-job notes; all listed dependencies OK; styling with
Tailwind CSS + daisyUI using daisyUI's built-in **coffee** theme.

---
## Stage 6: Ship it
**He can run:** `docker compose up` and everything works; the README has screenshots and a diagram.
Steps: Dockerfiles for api and web; full compose; GitHub Actions (ruff, mypy, pytest, compose smoke test, frontend build); a cron example for the daily run; `master.example.json`; a public-demo mode with sample postings and the mock LLM; README with architecture diagram, a "what I'd improve" section and an honest note about AI-assisted code; optional PDF/DOCX CV output.
**Open questions (ask):** repo visibility; whether to deploy the public demo at all (watch costs).

---
## Backlog (not scheduled)
Real commute times instead of the rough table; English CV variant; de-duplicate the same job across sources; interview prep per match; Gupy once its API is verified and its terms allow it; Celery or Arq wrapping the same functions if he ever wants it.
