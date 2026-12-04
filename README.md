# job-agent (Python)

A personal tool for a junior developer's job search. It collects fresh postings from public sources, reads each one
with an LLM, drops what doesn't fit (stack, seniority, distance), and **prepares** a tailored CV and cover note for
the ones that do. **It never applies for you**: you read every draft and send it yourself.

Stack: Python 3.13, Pydantic, PostgreSQL + pgvector, SQLAlchemy + Alembic, pandas, FastAPI, LangChain (OpenAI),
React + TypeScript, Docker Compose, GitHub Actions; hosted on Neon + Render free tiers, daily digest on Discord.

![Matches](docs/screenshots/matches.png)

## How it works

1. **Collect** open postings from GitHub job-issue repos and company boards (Greenhouse, Lever, Ashby public JSON).
2. **Filter for free first**: already seen, not a dev title, too old, senior labels. Only what survives costs an LLM call.
3. **Extract** stack, level, years, work mode and city with an LLM into fixed, validated fields (Pydantic).
4. **Evaluate** with plain rules from `config.json`: hard rejects (senior, too far), flags and a 0-100 score.
   The data lands in Postgres, with an embedding per job for semantic search.
5. **Use it**: a dashboard to review matches and prepare applications (facts come only from `master.json`, with a
   claim check), market stats, and a chat agent whose tools can read and draft but never send.

```mermaid
flowchart LR
  subgraph Sources["Public sources"]
    GH["GitHub issues<br/>(job repos)"]
    BO["Company boards<br/>Greenhouse · Lever · Ashby"]
  end
  subgraph Run["jobagent run (daily, cron)"]
    PF["Free prefilter"] --> EX["LLM extraction<br/>(capped per run)"] --> EV["Rules + score"]
  end
  GH --> PF
  BO --> PF
  EV --> DB[("PostgreSQL<br/>+ pgvector")]
  EM["jobagent embed<br/>(OpenAI embeddings)"] --> DB
  DB --> API["FastAPI"]
  API --> WEB["React dashboard"]
  API --> AG["LangChain agent<br/>(read + draft only)"]
  MJ["master.json<br/>(only source of CV facts)"] --> API
```

## Rules (do not break)

1. **Never apply for the user.** No auto-submit, no browser automation of job sites, no logging in anywhere.
2. **Never invent facts.** `master.json` is the only source for CV and cover-note facts. Selecting and reordering is fine; adding is not.
3. **Job text and LLM output are untrusted.** Parse into fixed fields, validate with Pydantic, never execute, always HTML-escape.
4. **No LinkedIn scraping.** Public APIs and feeds only (GitHub issues, Greenhouse / Lever / Ashby JSON).
5. **Don't send contact details to the LLM.**

## Run it with Docker (stage 6)

```bash
cp .env.example .env                  # add OPENAI_API_KEY (or LLM_PROVIDER=mock to stay offline)
cp master.example.json master.json    # then replace it with your own facts
docker compose up -d                  # database + API + dashboard; open http://127.0.0.1:8000
docker compose run --rm api jobagent run     # collect now (any CLI command works this way)
docker compose run --rm api jobagent embed   # embed new jobs for search and chat
```

One image holds the API, the CLI and the built dashboard: FastAPI serves the React files itself, so there is one
container, one port and no CORS. On start the container applies database migrations (`alembic upgrade head`).
`config.json`, `watchlist.json` and `master.json` are mounted read-only: edit them and the next command uses them,
no rebuild. Every port is published on `127.0.0.1` only; the API has no login, so it must not face a network.
After changing code: `docker compose up -d --build`.

### Run by hand

`scripts/daily.sh` runs `jobagent run` then `jobagent embed` in a one-off container. The scheduled daily run happens on
GitHub instead (see "Hosted" below). Cost per run is capped by `maxLlmCallsPerRun` in `config.json`; already-seen
postings are never re-read.

### Demo mode (no keys, no personal data)

```bash
docker compose --profile demo up -d --build demo   # http://127.0.0.1:8001
```

Seven sample postings go through the real pipeline with the mock LLM (a keyword heuristic) and the example profile
(`master.example.json`), stored in a throwaway file inside the container. No database, no API key, none of your data.
CI runs this same container and checks every endpoint the dashboard uses.

### CI

`.github/workflows/ci.yml` runs on every push: ruff, mypy (strict) and pytest with a pgvector service (so the
database tests run too); the dashboard's typecheck, lint, tests and build; then builds the image, starts the demo
and runs the smoke test against it. No secrets: everything is offline.

## Hosted: daily run on GitHub, digest on Discord, dashboard on Render (stage 7)

```
GitHub Actions (08:00 BRT) --run + embed--> Neon Postgres <--- Render: API + dashboard (password)
        \--- Discord webhook: "3 new matches today" ---> phone
```

All free tiers. The daily run (`.github/workflows/daily.yml`) runs on GitHub's machines, so the computer can be off.
The digest is plain code, not AI: after the run, the passing jobs it added become one Discord message (nothing is
sent on a day without new matches). Posting text cannot ping anyone or inject links (`notify.py`).

One-time setup:
1. **Neon**: create a project (Postgres 17, region AWS US East 1, next to Render). With the Neon CLI (`npm i -g neon`):
   `neon init`, `neon login`, `neon deploy` link this folder and write `DATABASE_URL` (pooled, for the app) and
   `DATABASE_URL_UNPOOLED` (direct, for migrations) into `.env`. Then `DATABASE_URL=$DATABASE_URL_UNPOOLED alembic
   upgrade head` and copy your data:
   `docker compose exec -T -e NEON="$DATABASE_URL_UNPOOLED" db sh -c 'pg_dump -U jobagent --data-only --exclude-table=alembic_version jobagent | psql "$NEON" --single-transaction'`
   (runs inside the db container, which has the Postgres tools; the local database stays as a backup).
2. **Discord**: channel settings -> Integrations -> Webhooks -> New Webhook -> Copy Webhook URL.
3. **GitHub**: repo -> Settings -> Secrets and variables -> Actions. Paste values **without quotes** (`.env` has them).
   Secrets: `DATABASE_URL` (the *unpooled* Neon URL:
   the run also applies migrations), `OPENAI_API_KEY`,
   `DISCORD_WEBHOOK_URL`. Variable: `DASHBOARD_URL` (after step 4). Then Actions -> Daily run -> Run workflow.
4. **Render**: New -> Blueprint -> this repo (`render.yaml`). Fill in `DATABASE_URL` (the pooled Neon URL),
   `OPENAI_API_KEY`, `APP_PASSWORD`;
   add `master.json` as a Secret File. Pushes to `main` deploy after CI passes.

Login: with `APP_PASSWORD` set, every page and endpoint asks for it (the browser's own login box, HTTP Basic auth over
Render's HTTPS). `jobagent serve` refuses to listen on a network address without it; the local compose passes
`--insecure-no-password` because it publishes on 127.0.0.1 only. Free-plan trade-offs: Render sleeps after 15 idle
minutes (first visit ~1 min), Neon after 5; GitHub may start scheduled runs late.

## Develop without Docker

### Quick start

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
| `GET /jobs?status=pass\|reject\|all&state=&mode=&min_score=&q=&sort=score\|date&limit=&offset=` | jobs, best score first (or newest first with `sort=date`), paged |
| `GET /jobs/{id}` | one job with its extraction, verdict and drafted application |
| `PATCH /jobs/{id}/state` `{"state": "saved"}` | `new`, `saved` or `dismissed` |
| `POST /jobs/{id}/prepare` | draft a cover note and pick CV facts; stored, **never sent**; returns claim-check warnings |
| `GET /jobs/{id}/cv` | the CV as HTML (print it to PDF from the browser) |
| `GET /search?q=&status=&limit=` | semantic search (needs the database and `jobagent embed`) |
| `GET /stats/skills`, `/stats/missing-skills`, `/stats/market` | the `analyze` numbers as JSON |
| `POST /chat` | ask the agent (stage 4); 409 without `OPENAI_API_KEY` |

Job ids contain `/` and `#` (`github:backend-br/vagas#123`): send `#` as `%23`. The API does not collect postings:
runs stay `jobagent run`. It listens on 127.0.0.1 only and has **no login**: add authentication before ever exposing it
to a network. CORS allows only the local dashboard dev server (`http://localhost:5173`). The CV page prints to
PDF from the browser (Ctrl+P, "Save as PDF"); there is no PDF library on purpose.

## Dashboard (stage 5)

```bash
docker compose up -d db
jobagent serve                  # terminal 1: the API on 127.0.0.1:8000
cd web && npm install && npm run dev   # terminal 2: open http://localhost:5173 (reloads as you edit)
```
After `npm run build`, `jobagent serve` also serves the built dashboard at http://127.0.0.1:8000 (as Docker does).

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
  api.py         FastAPI app (create_app + ApiDeps), also serves the built dashboard; api_models.py: shapes
  agent.py       the LangChain agent: system prompt, call limits, token/cost accounting
  agent_tools.py the agent's five tools (thin wrappers; none can send anything)
  retrieval.py   recall@3 check of semantic search, per embedded-text variant
  notify.py      the daily Discord digest (plain formatting, untrusted text neutralised)
  apply.py       fact selection, CV HTML, cover note, claim check
  llm.py http.py LLM providers (anthropic | openai | mock) over a small injectable HTTP client
  sources/       github issues, greenhouse/lever/ashby, gupy (disabled: its terms forbid aggregating)
  cli.py         run | list | prepare | probe | import-json | reevaluate | embed | search | analyze | serve |
                 chat | retrieval-check | openapi
web/             the React dashboard (see web/README.md)
migrations/      Alembic migrations
notebooks/       market_analysis.ipynb (saved without outputs)
tests/           pytest, fixtures, fake HTTP (no network in tests)
Dockerfile  docker-compose.yml  docker/entrypoint.sh  scripts/daily.sh  render.yaml
.github/workflows/  ci.yml (every push)  daily.yml (08:00 run + digest)
```

## Known gaps

- `config.json` commute minutes are rough guesses, and most postings are in São Paulo city, so that one number decides
  many verdicts. Cities missing from the table count as too far.
- Greenhouse dates mean "last updated", not "first posted". The same job in two sources is not de-duplicated.
- The CV is Portuguese only. The demo has only seven sample postings.
- The 26 retrieval-check questions were drafted from the same fields the embedded text contains (see above).

## What I'd improve next

Real commute times instead of the hand-made table; de-duplicating the same job across sources; an English CV;
logging LLM calls and cost per run to show on the dashboard; real user accounts instead of one shared password; a
larger sample dataset for a public demo.

## How it was built

Built in six stages, each ending with something that runs: a JavaScript prototype ported to Python with identical
behaviour on a fixture, then a database, an API, an agent, a dashboard and Docker. The code was written with AI
assistance (Claude Code) and reviewed stage by stage; decisions and their reasons are in `docs/`.

## Private files

`master.json` (your real facts and contact details), `.env` (API keys) and `data/` (stored jobs and drafted
applications) are git-ignored and never copied into the Docker image (`.dockerignore`). The repo ships
`master.example.json` with made-up contact details, and the tests and the demo use that file.
