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
## Stage 5: DONE (2026-12-02). React dashboard
**He can run:** `jobagent serve`, then `cd web && npm install && npm run dev` and open http://localhost:5173. README "Dashboard".
Built: `web/` (Vite, React 19, TypeScript 5.9 strict, Tailwind 4 + daisyUI 5 coffee theme, TanStack Query, React Router 8,
Recharts, oxlint), pages Matches / Saved / Rejected / Dismissed / job page / Stats / Chat, generated API types
(`jobagent openapi` + `npm run gen:api`), `/stats/missing-skills` endpoint, `scripts/smoke.mjs`. Tests: 7 component tests
(flags and reasons render, javascript: links never become links, dismiss removes the job and sends the PATCH, filters reach
the API, prepare shows warnings and a sandboxed CV, chat shows tools and handles a missing key), 2 new API tests.
Verified on his real data: smoke test passed, screenshots in `docs/screenshots/`.
**Answered 2026-12-02:** Recharts; no notes; dependencies OK; Tailwind + daisyUI coffee theme. **Deviations (explained):**
TypeScript 5.9 instead of 7 (openapi-typescript needs 5); oxlint (template default) instead of ESLint.
**Learned:** Recharts animation leaves bars at zero in headless screenshots (disabled); the live agent missed an older
remote match, so `recent_matches` now defaults to 30 days and filters by mode.

---
## Stage 6: Ship it (PLAN, waiting for his go)
**He can run:** `docker compose up` and everything works (database, API, dashboard); a daily run from cron; CI on every push.

Steps, in order:
1. **API image** (`Dockerfile`): python:3.13-slim, `pip install .` (no dev extras), non-root user, `jobagent serve` bound to
   0.0.0.0 *inside* the container only, published as `127.0.0.1:8000` on his machine (still local-only).
2. **Dashboard**: build `web/` (`npm run build`) and serve the static files. Two options (question 1): FastAPI serves
   `web/dist` at `/` (one container, no CORS, nothing new to explain), or a separate small nginx container.
3. **Full compose**: `db`, `api` (waits for a healthy db, runs `alembic upgrade head` on start), dashboard; `.env` for secrets;
   `master.json`, `config.json`, `watchlist.json` mounted read-only, so he edits them without rebuilding.
4. **Daily run**: a documented cron line, e.g. `0 8 * * * cd ~/Work/job-agent-py && docker compose run --rm api sh -c
   "jobagent run && jobagent embed"`, plus a `make`-free `scripts/daily.sh` he can also run by hand.
5. **CI** (GitHub Actions, `.github/workflows/ci.yml`): ruff, mypy, pytest with a `pgvector/pgvector:pg17` service (all
   integration tests), frontend typecheck / lint / test / build, and a compose smoke test (build images, `up`, `npm run
   test:smoke` against fixture data with the mock LLM). No secrets needed: everything runs offline.
6. **Demo mode**: `DEMO=1` loads the fixture postings and `master.example.json`, mock LLM and fake embeddings, so anyone can
   try it without keys or his profile. Never his real data.
7. **README**: an architecture diagram (Mermaid, renders on GitHub), "how it works" in five steps, screenshots, "what I'd
   improve", and an honest note that the code was written with AI assistance and reviewed by him.
8. **Before any public push** (only if he makes the repo public): move personal parts of `docs/context.md` out of git and
   rewrite history (it is in earlier commits); check no secrets or personal data remain (`git log -p` scan).

**Tests:** CI itself; a test that the API serves the dashboard's `index.html` (if option A); the compose smoke test.
**Done when:** `docker compose up` works on a fresh clone with only `.env` and `master.json` added, CI is green on GitHub,
and the README explains the project to a recruiter in two minutes.

**Open questions (ask at the start):**
1. Serve the dashboard from FastAPI (one container, recommended) or from a separate nginx container?
2. Daily run: what time, and should it also embed new jobs (cheap) every time?
3. PDF CV: is printing from the browser enough, or does he want a `jobagent cv --pdf` command (needs a PDF library,
   e.g. WeasyPrint, which pulls in system packages)?
4. Repo visibility: stay private, or prepare it to go public (then step 8 is required)? Deploy a public demo at all
   (costs; the plan assumes no)?

---
## Backlog (not scheduled)
Real commute times instead of the rough table; English CV variant; de-duplicate the same job across sources; interview prep per match; Gupy once its API is verified and its terms allow it; Celery or Arq wrapping the same functions if he ever wants it.
