# job-agent (Python)

Collects junior developer postings from public sources, extracts the requirements with an LLM, filters out
what doesn't fit you (stack, seniority, distance, location rules), and **prepares** a tailored CV and cover note
for the ones that do. It never applies for you.

Stages 1 to 5 of the Python rewrite are done: the tested core and a CLI; PostgreSQL + pgvector storage with
embeddings, semantic search and a pandas market analysis; a FastAPI HTTP API; a LangChain chat agent with tools and
a small retrieval check; and a React dashboard. Stage 6 adds Docker for everything and CI.

![Matches](docs/screenshots/matches.png)

## Rules (do not break)

1. **Never apply for the user.** No auto-submit, no browser automation of job sites, no logging in anywhere.
2. **Never invent facts.** `master.json` is the only source for CV and cover-note facts. Selecting and reordering is fine; adding is not.
3. **Job text and LLM output are untrusted.** Parse into fixed fields, validate with Pydantic, never execute, always HTML-escape.
4. **No LinkedIn scraping.** Public APIs and feeds only (GitHub issues, Greenhouse / Lever / Ashby JSON).
5. **Don't send contact details to the LLM.**

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env            # add a key, or set LLM_PROVIDER=mock to stay offline
cp master.example.json master.json   # then replace it with your own facts

pytest                          # offline; the Postgres tests are skipped (see below)
jobagent run --fixture tests/fixtures/issues.json --now 2026-11-27T12:00:00Z   # offline demo
jobagent list                   # best matches first (--status reject to see why jobs were dropped)
jobagent prepare "<job id>"     # writes data/applications/<id>.cover.txt and .cv.html
jobagent run                    # real run: GitHub issues + watchlist.json companies
jobagent probe <company-slug>   # which board (greenhouse / lever / ashby) hosts a company?
```

`jobagent` is installed by `pip install -e .`; `python -m jobagent` works too.

## Database, embeddings and analysis (stage 2)

Without `DATABASE_URL`, jobs are kept in `data/jobs.json` as before. With it, they live in PostgreSQL, which also
stores one embedding (vector) per job for semantic search.

```bash
docker compose up -d db         # Postgres 17 + pgvector on 127.0.0.1:5433 (data in a docker volume)
# add DATABASE_URL to .env (the line is in .env.example)
alembic upgrade head            # create or update the tables
jobagent import-json            # one-off: copy data/jobs.json into the database (no LLM calls)

jobagent run                    # same as before, now writing to Postgres
jobagent reevaluate --dry-run   # after editing config.json: what would change? (no LLM calls)
jobagent reevaluate             # apply it
jobagent embed                  # embed new/changed jobs with OpenAI text-embedding-3-small (cheap; prints the cost)
jobagent search "vaga júnior react typescript"
jobagent analyze                # top skills, work mode, distance, postings per week
jupyter lab notebooks/market_analysis.ipynb   # the same analysis with charts
```

Postgres tests (they use a separate `jobagent_test` database that the container creates):
```bash
TEST_DATABASE_URL=postgresql+psycopg://jobagent:jobagent@localhost:5433/jobagent_test pytest
```

## HTTP API (stage 3)

```bash
jobagent serve                  # http://127.0.0.1:8000 ; try every endpoint at http://127.0.0.1:8000/docs
```

| Endpoint | What it does |
|---|---|
| `GET /health` | storage in use, number of jobs, last run, whether search is available |
| `GET /jobs?status=pass\|reject\|all&state=&mode=&min_score=&q=&limit=&offset=` | jobs, best score first, paged |
| `GET /jobs/{id}` | one job with its extraction, verdict and drafted application |
| `PATCH /jobs/{id}/state` `{"state": "saved"}` | `new`, `saved` or `dismissed` |
| `POST /jobs/{id}/prepare` | draft a cover note and pick CV facts; stored, **never sent**; returns claim-check warnings |
| `GET /jobs/{id}/cv` | the CV as HTML (print it to PDF from the browser) |
| `GET /search?q=&status=&limit=` | semantic search (needs the database and `jobagent embed`) |
| `GET /stats/skills`, `/stats/missing-skills`, `/stats/market` | the `analyze` numbers as JSON |
| `POST /chat` | ask the agent (stage 4); 409 without `OPENAI_API_KEY` |

Job ids contain `/` and `#` (`github:backend-br/vagas#123`): send `#` as `%23`. The API does not collect postings:
runs stay `jobagent run`. It listens on 127.0.0.1 only and has **no login**: add authentication before ever exposing it
to a network. CORS allows only the local dashboard dev server (`http://localhost:5173`).

## Dashboard (stage 5)

```bash
docker compose up -d db
jobagent serve                  # terminal 1: the API on 127.0.0.1:8000
cd web && npm install && npm run dev   # terminal 2: open http://localhost:5173
```

Pages: **Matches** (passed, not yet saved or dismissed), **Saved**, **Rejected** (with the reasons, to tune
`config.json`), **Dismissed**, a **job page** (why it passed or failed, your stack highlighted, *Prepare application*:
cover note + claim-check warnings + CV preview), **Stats** (skills, skills you don't list, work mode, distance,
postings per week) and **Chat** (the agent, with the tools it used and the cost of each answer).
Save / Dismiss / Restore are states you set; nothing is ever sent.

Built with React + TypeScript (Vite), Tailwind CSS + daisyUI (coffee theme), TanStack Query, React Router and Recharts.
The API types are generated from the OpenAPI schema (`npm run gen:api`), so a backend change becomes a type error.
Posting text is rendered as plain text, links only when they are `https://`, and the CV preview is a sandboxed iframe.
Checks: `npm run typecheck`, `npm run lint`, `npm test` (component tests, mocked API), `npm run test:smoke` (live API).

| Stats | Job page |
|---|---|
| ![Stats](docs/screenshots/stats.png) | ![Job](docs/screenshots/job.png) |

## Chat agent (stage 4)

```bash
jobagent chat                   # ask in the terminal: "what's new that fits me?", "which skill am I missing most?"
```
Also available as `POST /chat` in the API (send the conversation; the reply includes the tools the agent used).

The agent (LangChain 1.x `create_agent`, OpenAI `gpt-4o-mini`) is a thin layer over tested code. It has five tools:
`search_postings`, `recent_matches`, `market_stats` (a fixed list of metrics, no SQL from the model), `score_match`,
and `draft_application`, which only saves a draft. **No tool can send, apply, email, log in or browse.** Posting text
is treated as data, never as instructions. Limits per question: 6 tool calls, 8 model calls, 800 output tokens per call.

**Cost:** each answer prints its tokens and estimated cost; a typical question costs about US$0.0002-0.0003, so the
US$5 monthly budget covers thousands of questions. Set the same limit on the OpenAI account as a hard stop.

### Retrieval check
`jobagent retrieval-check` embeds 26 hand-checked questions (`tests/retrieval/questions.json`) and every job, then
measures recall@3: the share of expected jobs found in the top 3. Measured on 2026-12-02 over 46 postings:

| embedded text | recall@3 | questions with no hit |
|---|---|---|
| short: title, company, stack, level, mode, city (**used now**) | 0.97 | 0 |
| full: title, company, stack + 3000 characters of body | 0.91 | 1 |

The short text also costs about 15 times fewer tokens. Caveat: the questions were drafted from the same structured
fields the short text contains, which favours it; they are small and hand-made on purpose (no reranking, no hybrid search).

Schema changes: edit `src/jobagent/db.py`, then `alembic revision --autogenerate -m "what changed"`,
**read the generated file** (autogenerate misses things, e.g. extensions), then `alembic upgrade head`.

## How a run works

`collect -> skip seen -> dev-title check -> age check -> free prefilter -> LLM extract -> evaluate -> store`

Free checks run before any LLM call, and `maxLlmCallsPerRun` in `config.json` caps spend. A posting whose
extraction fails is not stored, so the next run retries it.

## Layout

```
config.json  watchlist.json  master.example.json  .env.example
src/jobagent/
  models.py      Pydantic models for every file and record
  text.py        norm, stack aliases, HTML helpers
  prefilter.py   free checks (labels, title tags, senior titles)
  extract.py     LLM prompt, tolerant JSON parsing, offline heuristic
  filter.py      hard rejects, flags and the 0-100 score (pure functions)
  pipeline.py    the run loop above
  repository.py  Repository protocol + in-memory and JSON-file implementations
  db.py          database tables (SQLAlchemy 2.0); pg_repository.py: the Postgres Repository + vectors
  embeddings.py  Embedder interface, OpenAI + offline fake, embed only new/changed jobs
  analytics.py   pandas market analysis (pure functions over a DataFrame)
  api.py         FastAPI app (create_app + ApiDeps); api_models.py: request/response shapes
  agent.py       the LangChain agent: system prompt, call limits, token/cost accounting
  agent_tools.py the agent's five tools (thin wrappers; none can send anything)
  retrieval.py   recall@3 check of semantic search, per embedded-text variant
web/             the React dashboard (see web/README.md)
  apply.py       fact selection, CV HTML, cover note, claim check
  llm.py http.py LLM providers (anthropic | openai | mock) over a small injectable HTTP client
  sources/       github issues, greenhouse/lever/ashby, gupy (disabled: its terms forbid aggregating)
  cli.py         run | list | prepare | probe | import-json | reevaluate | embed | search | analyze | serve |
                 chat | retrieval-check | openapi
migrations/      Alembic migrations          docker-compose.yml  the local database
notebooks/       market_analysis.ipynb (saved without outputs)
tests/           pytest, fixtures, fake HTTP (no network in tests)
```

## Known gaps

- Live GitHub / Greenhouse / Lever / Ashby calls have not been run against the real services yet (only fakes). Expect small fixes on the first real run.
- `config.json` commute minutes are rough guesses; cities missing from the table count as too far.
- The Gupy endpoint and parameter names are unverified; keep it disabled until you have checked a real response and Gupy's terms.
- Greenhouse and Ashby dates mean "last updated", not "first posted". The same job in two sources is not de-duplicated.
- The CV is Portuguese only.

## Private files

`master.json` (your real facts and contact details), `.env` (API keys) and `data/` (stored jobs and drafted
applications) are git-ignored. The repo ships `master.example.json` with made-up contact details, and the tests
use that file, so they pass on a fresh clone.
