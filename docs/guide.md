# Running, deploying and developing

The detailed how-to for the project described in the [README](../README.md): run it with Docker, deploy it on free
tiers, develop without Docker, and a tour of each part (database, API, dashboard, chat agent).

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
cron-job.org (07:17 BRT) --starts--> GitHub Actions --run + embed--> Neon Postgres <--- Render: API + dashboard (password)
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
5. **On-time start** (GitHub's own schedule ran hours late or not at all): a free cron service starts the workflow.
   - GitHub -> Settings -> Developer settings -> Personal access tokens -> Fine-grained tokens -> Generate new token.
     Repository access: *Only select repositories* -> this repo. Permissions: *Actions: Read and write* (nothing
     else). The token can start workflows in this repo and do nothing else.
   - cron-job.org -> Create cronjob. URL
     `https://api.github.com/repos/<owner>/<repo>/actions/workflows/daily.yml/dispatches`; schedule every day 07:17,
     time zone America/Sao_Paulo. Advanced: method `POST`; headers `Accept: application/vnd.github+json`,
     `Authorization: Bearer <token>`, `X-GitHub-Api-Version: 2022-11-28`, `Content-Type: application/json`,
     `User-Agent: jobagent-cron`; body `{"ref":"main"}`. GitHub answers `204 No Content` on success.
   - "Test run" starts a real run (harmless: known jobs are skipped, the digest only lists new matches).
   `daily.yml` has no `schedule:` of its own (GitHub's ran hours late), so this cron job is the only daily trigger.
   Expiration: *No expiration* (a fine-grained token otherwise stops working on its expiry date, and the daily run with
   it). If it is ever revoked or leaked, make a new one and paste it into the cron job.

Login: with `APP_PASSWORD` set, every page and endpoint asks for it (the browser's own login box, HTTP Basic auth over
Render's HTTPS). `jobagent serve` refuses to listen on a network address without it; the local compose passes
`--insecure-no-password` because it publishes on 127.0.0.1 only. Free-plan trade-offs: Render sleeps after 15 idle
minutes (first visit ~1 min), Neon after 5; GitHub's own scheduler started runs hours late or skipped them (hence step 5).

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
| `POST /jobs/{id}/prepare` | draft a cover note and pick CV facts; stored, **never sent**; returns claim-check warnings and the ATS keyword report (`selection.keywords`) |
| `GET /jobs/{id}/cv` | the CV as HTML (print it to PDF from the browser) |
| `GET /search?q=&status=&limit=` | semantic search (needs the database and `jobagent embed`) |
| `GET /stats/skills`, `/stats/missing-skills`, `/stats/market` | the `analyze` numbers as JSON |
| `POST /chat` | ask the agent (stage 4); 409 without `OPENAI_API_KEY` |
| `POST /chat/stream` | the same, streamed as Server-Sent Events (`token`, `tool`, then `done` with the full reply, or `error`); the dashboard uses this |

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
cover note + claim-check warnings + ATS keyword report + CV preview), **Stats** (skills, skills you don't list, work mode, distance,
postings per week) and **Chat** (the agent, with the tools it used and the cost of each answer). Chat answers stream in
as the model writes them and are rendered as Markdown (no raw HTML, no images, only https links).
Every job shows when it was **posted** (the board's date) and when the daily scan **found** it (date and time, in
your browser's time zone); the top bar shows the time of the **last scan**. A job whose board gives no date shows only
"found".
Save / Dismiss / Restore are states you set; nothing is ever sent.

Built with React + TypeScript (Vite), Tailwind CSS + daisyUI (night theme), TanStack Query, React Router and Recharts.
The API types are generated from the OpenAPI schema (`npm run gen:api`), so a backend change becomes a type error.
Posting text is rendered as plain text, links only when they are `https://`, and the CV preview is a sandboxed iframe.
Checks: `npm run typecheck`, `npm run lint`, `npm test` (component tests, mocked API), `npm run test:smoke` (live API).

| Stats | Job page |
|---|---|
| ![Stats](screenshots/stats.png) | ![Job](screenshots/job.png) |

## Chat agent (stage 4)

```bash
jobagent chat                   # ask in the terminal: "what's new that fits me?", "which skill am I missing most?"
```
Also available as `POST /chat` in the API (send the conversation; the reply includes the tools the agent used).

The agent (LangChain 1.x `create_agent`, OpenAI `gpt-4.1-mini`) is a thin layer over tested code. It has five tools:
`search_postings`, `recent_matches`, `market_stats` (a fixed list of metrics, no SQL from the model), `score_match`,
and `draft_application`, which only saves a draft. **No tool can send, apply, email, log in or browse.** Posting text
is treated as data, never as instructions. Limits per question: 6 tool calls, 8 model calls, 800 output tokens per call.

**Cost:** each answer prints its tokens and estimated cost; a typical question costs about US$0.0002-0.0003, so the
US$5 monthly budget covers thousands of questions. Set the same limit on the OpenAI account as a hard stop.

### MCP: the same tools for an outside agent
Set `MCP_TOKEN` (in Render's environment, or `.env` locally) and the server also answers at `/mcp`, the
[Model Context Protocol](https://modelcontextprotocol.io) endpoint, so another agent (e.g. Hermes on a VPS, talking
to you on Discord) can use the tools. Make a token with
`python -c 'import secrets; print(secrets.token_urlsafe(32))'` (`serve` refuses one under 32 characters).

- **Read:** `list_jobs` (the dashboard's filters), `search_postings`, `recent_matches`, `market_stats`,
  `score_match`, `get_draft` (a stored draft, free).
- **Write, only when you ask:** `set_job_state` (`new`, `saved` or `dismissed`; undo it on the dashboard) and
  `draft_application` (the dashboard's drafting: facts from `master.json` only, claim check, stored, never sent;
  at most 10 a day, counted in the database).
- **Never offered:** the CV, the only output with your email and phone (open it on the dashboard). The outside agent
  may have a terminal or a browser and posting text is untrusted, so a misled agent finds nothing that leaks,
  sends anything, or costs more than 10 drafts a day.
- **Its own key:** `/mcp` needs `Authorization: Bearer <MCP_TOKEN>`; the dashboard password does not open it and
  the token opens nothing else. So the outside agent never needs the dashboard password. Rotate the token in Render.
- Stateless JSON over HTTP (`src/jobagent/mcp_server.py`, the official `mcp` SDK), so a restart loses nothing.

Hermes (`~/.hermes/config.yaml` on the VPS):
```yaml
mcp_servers:
  jobagent:
    url: "https://<your-service>.onrender.com/mcp"
    headers: { Authorization: "Bearer <MCP_TOKEN>" }
    connect_timeout: 120   # Render's free plan takes about a minute to wake
    timeout: 120
    lazy: true             # connect on the first tool call, not every time Hermes starts
    tools:
      include: [list_jobs, search_postings, recent_matches, market_stats, score_match,
                get_draft, set_job_state, draft_application]
      resources: false     # this server has no MCP resources or prompts: hide Hermes's generic helpers
      prompts: false
```
`lazy` needs one live connection first to cache the tool list: start Hermes once with Render awake. Make sure the
Hermes Discord bot answers only you (its gateway has an allowed-users setting), or others can ask about your search.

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

`collect -> skip seen -> dev-title check -> age check -> skip duplicates -> free prefilter -> LLM extract -> evaluate -> store`

Free checks run before any LLM call, and `maxLlmCallsPerRun` in `config.json` caps spend. A posting whose
extraction fails is not stored, so the next run retries it.

**Duplicates** (`dedupe.py`): the same job posted in two sources (e.g. one issue in backend-br, frontendbr and
react-brasil) is kept once: same title and company (ignoring case, accents, punctuation and tags such as
`[Remoto]`), a different source, posted within 14 days. The first source collected wins; the copies cost no LLM
call, are not stored and are not in the digest. The run's JSON summary counts them as `duplicates` and the log
says `duplicate of <id>: <id>`. Two postings from the **same** source are never merged: a company board often lists
several openings with one title (one per team).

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
  apply.py       fact selection, CV HTML (the layout of his own PDF CV), cover note, claim check
  ats.py         ATS keywords: what the posting asks for, in its spelling; on the CV / in his facts / missing
  llm.py http.py LLM providers (anthropic | openai | mock) over a small injectable HTTP client
  sources/       github issues, greenhouse/lever/ashby, gupy (disabled: its terms forbid aggregating)
  cli.py         run | list | prepare | probe | import-json | reevaluate | embed | search | analyze | serve |
                 chat | retrieval-check | openapi
web/             the React dashboard (see ../web/README.md)
migrations/      Alembic migrations
notebooks/       market_analysis.ipynb (saved without outputs)
tests/           pytest, fixtures, fake HTTP (no network in tests)
Dockerfile  docker-compose.yml  docker/entrypoint.sh  scripts/daily.sh  render.yaml
.github/workflows/  ci.yml (every push)  daily.yml (07:17 run + digest)
```

## Private files

`master.json` (your real facts and contact details), `.env` (API keys) and `data/` (stored jobs and drafted
applications) are git-ignored and never copied into the Docker image (`.dockerignore`). The repo ships
`master.example.json` with made-up contact details, and the tests and the demo use that file.
