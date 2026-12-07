# job-agent

**A personal job-search assistant for a junior developer.** It collects fresh job postings from public sources, reads
each one with an LLM, filters out what doesn't fit (stack, seniority, distance), and prepares a tailored CV and cover
note for the ones that do. A chat agent answers questions about the postings and the market, and a daily digest tells
me about new matches while my computer is off.

**It never applies for me.** It prepares drafts; I read every one and send it myself.



https://github.com/user-attachments/assets/e4b049cb-3614-41d6-ad47-654779e24bac



![Matches](docs/screenshots/matches.png)

I built it for my own job search, and as a portfolio project: a real stack (database, API, agent, dashboard, CI,
hosting) small enough that I can explain every part.

# Jobagent has its own MCP, which agents can connect to.

<img width="1187" height="580" alt="screenshot-2026-12-07_10-24-08" src="https://github.com/user-attachments/assets/650f988b-5e3e-41d0-be48-2576cc0ad272" />


## What it does

- **Finds postings few people see.** Public feeds only: GitHub job-issue repos and company boards (Greenhouse, Lever,
  Ashby JSON). No LinkedIn scraping, no logins, no browser automation.
- **Filters before it spends money.** Cheap checks (already seen, the same job from another source, not a dev title,
  too old, senior label) run first. Only what survives is read by an LLM, with a hard cap on calls per run.
- **Understands each posting.** The LLM fills a fixed, validated form (stack, level, years required, work mode, city).
  Plain rules from `config.json` then reject, flag and score it from 0 to 100, including commute time.
- **Prepares applications honestly.** The CV and cover note are built only from facts in my own `master.json`
  (selecting and reordering is allowed, adding is not), and a claim check flags anything that isn't backed by it.
  For applicant tracking systems (ATS), the CV uses the posting's own words for skills I have ("NodeJS", "APIs
  RESTful") and the job page reports which of the posting's keywords the CV covers. Keywords I lack are listed as gaps,
  never added.
- **Lets me explore.** A React dashboard (matches, saved, rejected with reasons, stats, sort and filters), semantic
  search, and a chat agent: "what's new that fits me?", "which skill am I missing most?". The same tools are
  offered over **MCP** (`/mcp`, its own token), so an outside agent can list, save and draft too, but never read the CV.
- **Runs on its own.** Every morning a job collects new postings and posts the new matches to Discord. GitHub's own
  scheduler ran hours late (and once not at all), so a free cron service starts the workflow on time through the
  GitHub API, with a token that can do nothing else; GitHub's schedule stays as a backup.

## How it works

```mermaid
flowchart LR
  subgraph Sources["Public sources"]
    GH["GitHub issues<br/>(job repos)"]
    BO["Company boards<br/>Greenhouse · Lever · Ashby"]
  end
  CR["cron-job.org<br/>07:17"] -. "starts" .-> Daily
  subgraph Daily["Daily run (GitHub Actions)"]
    PF["Free prefilter"] --> EX["LLM extraction<br/>(capped per run)"] --> EV["Rules + score"]
    EV --> EM["Embeddings"]
  end
  GH --> PF
  BO --> PF
  EV --> DB[("PostgreSQL + pgvector<br/>(Neon)")]
  EM --> DB
  EV -. "new matches" .-> DC["Discord digest"]
  DB --> API["FastAPI<br/>(Render)"]
  API --> WEB["React dashboard"]
  API --> AG["LangChain agent<br/>(read + draft only)"]
  API -- "/mcp (own token)" --> EXT["Outside agent<br/>(never the CV)"]
  MJ["master.json<br/>(only source of CV facts)"] --> API
```

1. **Collect** open postings from the sources.
2. **Prefilter** for free: skip what is already stored, the same job from another source, not a developer role, too
   old, or labelled senior.
3. **Extract** the requirements with an LLM into validated fields (Pydantic). If extraction fails, the posting is not
   stored, so the next run retries it.
4. **Evaluate** with deterministic rules: hard rejects, flags, a score, and a reason for every rejection.
5. **Store and embed** in PostgreSQL. Each job gets a vector (pgvector) for semantic search.
6. **Notify and use**: a Discord message lists the new matches (plain code, no AI); the dashboard, API and agent read
   the same database.

## Stack

| Area | Choices |
|---|---|
| Language and data | Python 3.13, Pydantic v2 (every file, record and LLM answer is validated), pandas (market analysis, notebook) |
| Database | PostgreSQL 17 + **pgvector**: normal data and embeddings in one database. SQLAlchemy 2.0, Alembic migrations |
| AI | OpenAI `gpt-4.1-mini` (extraction, cover notes, agent), `text-embedding-3-small` (search), **LangChain** 1.x agent with five tools, the same tools offered over **MCP** |
| API | **FastAPI**, OpenAPI schema generated from the code, HTTP Basic login when hosted, a separate token for `/mcp` |
| Frontend | **React** 19 + **TypeScript** (strict), Vite, Tailwind CSS + daisyUI, TanStack Query, React Router, Recharts; API types generated from the OpenAPI schema |
| Quality | pytest (144 Python tests), Vitest + Testing Library (13), ruff, mypy `--strict`, oxlint; no network in tests |
| Delivery | Docker (multi-stage image), Docker Compose, **GitHub Actions** (CI and the daily run), cron-job.org (starts the run on time), Neon (database), Render (dashboard), Discord webhook |

Hosting is all free tiers (US$0), and OpenAI spending is capped by a per-run call limit and a US$5 monthly budget.

## How it was built

I built it in seven stages, each one ending with something that runs and is tested:

| Stage | What it added |
|---|---|
| 1. Core | A working JavaScript prototype ported to Python. On the same fixture, every verdict, reason and score matched the original. Pydantic models, injected HTTP client and LLM, a CLI |
| 2. Database | PostgreSQL + pgvector in Docker, Alembic, a `Repository` seam (JSON file or Postgres), embeddings, a pandas analysis and a notebook |
| 3. API | FastAPI over the stored jobs: list, filter, state changes, prepare, CV, search, stats |
| 4. Agent | A LangChain agent with five tools (none can send anything), plus a small retrieval check |
| 5. Dashboard | The React dashboard, with API types generated from the backend |
| 6. Ship it | Dockerfile, Compose, GitHub Actions CI, a demo mode with sample data |
| 7. Hosted | Daily run on GitHub Actions, Neon database, Render dashboard behind a password, Discord digest |

After stage 7, from real use:

- **On-time runs.** GitHub's scheduler skipped one run and started another 8.5 hours late, so an outside cron service
  now triggers the workflow through the GitHub API (`workflow_dispatch`) with a fine-grained token limited to this
  repo's Actions.
- **MCP endpoint.** The agent's tools are also served at `/mcp` for an outside agent (for example one running on a
  VPS and chatting through Discord). It has its own token, never the dashboard password. It can list, search, save or
  dismiss a job and draft an application (10 a day, stored and never sent), but it cannot read the CV, the only
  output with my contact details.
- **De-duplication.** The same job cross-posted to several GitHub job repos is kept once (`dedupe.py`).

Choices I can explain (the design is in [`docs/architecture.md`](docs/architecture.md)):

- **One database for everything.** Postgres + pgvector instead of SQLite + a separate vector store: filters and
  similarity search in one place, nothing to keep in sync.
- **The LLM is a thin layer over plain code.** It only extracts fields. Scoring, filtering, drafting and the digest
  are ordinary, tested functions, so results are repeatable and cheap.
- **Dependencies are injected.** The HTTP client, LLM, repository and clock are passed in, so tests use fakes and
  never touch the network. Domain code does no I/O.
- **Measured, not assumed.** Embedding a short structured text (title, company, stack, level, mode, city) found the
  right job in the top 3 for 97% of 26 test questions, against 91% for the full posting body, at about 1/15 of the
  tokens. That is why the app embeds the short text.
- **Bulk queries, not one per item.** When the database moved to a cloud region far from me, a "do I have this id?"
  query per posting (about 0.5 s each) made a run look frozen for 13 minutes. The run now loads the stored jobs once
  and checks in memory, and a test counts database calls so the loop cannot come back.
- **Duplicates only across sources.** The same title and company from a different source within 14 days is one job;
  two postings from the same company board are never merged, because a board lists several openings with one title.
  I replayed my own data to check the rule before relying on it.
- **Kept it simple on purpose.** No Redis or Celery (one daily job needs a cron schedule, not a queue), one backend and
  one frontend, no advanced RAG (a 26-question recall check is the ceiling).

**On AI assistance:** the code was written with AI assistance (Claude Code) and reviewed stage by stage. The plan,
decisions and rejected options are written down in [`docs/`](docs/), and every change comes with tests.

## Safety rules

These are enforced in code and tests, not only in this file:

1. **Never apply for me.** No auto-submit, no login to any job site. No agent tool can send, apply, email or browse.
2. **Never invent facts.** `master.json` is the only source for CV and cover-note facts; a claim check flags anything
   outside it.
3. **Posting text and LLM output are untrusted.** Parsed into fixed fields, validated, never executed, always
   escaped. The agent treats posting text as data, never as instructions. A posting titled `@everyone` cannot ping
   my Discord, and the CV preview runs in a sandboxed iframe.
4. **Contact details never reach the LLM.** A test checks the cover-note prompt.
5. **Public data only.** No LinkedIn scraping. One adapter for a site whose terms forbid aggregating its listings
   exists but stays disabled.
6. **An outside agent gets the least it can use.** Over MCP it has its own token (which opens nothing else), only
   read, save/dismiss and draft tools, a daily draft cap, and no way to fetch the CV. Posting text could try to steer
   it, so there is nothing for it to leak, send or spend much on.
7. **Secrets stay out of git and out of the image.** `master.json` and `.env` are git-ignored; the repo ships
   `master.example.json` with made-up contact details, and the tests and demo use that.

## Try it

You can see it running without keys, a database or any personal data, using the demo (seven sample postings, a mock
LLM, an example profile):

```bash
docker compose --profile demo up -d --build demo     # then open http://127.0.0.1:8001
```

Run it for real, with your own profile:

```bash
cp .env.example .env                  # add OPENAI_API_KEY (or LLM_PROVIDER=mock to stay offline)
cp master.example.json master.json    # then replace it with your own facts
docker compose up -d                  # database + API + dashboard on http://127.0.0.1:8000
docker compose run --rm api jobagent run
```

Everything else (hosting it on free tiers, running without Docker, the API, the agent, the schema) is in
[`docs/guide.md`](docs/guide.md).

## Project layout

```
src/jobagent/   the Python package
  sources/        GitHub issues and company-board adapters
  models.py       Pydantic models          extract.py   LLM prompt and tolerant parsing
  prefilter.py    free checks              filter.py    rules and the 0-100 score (pure functions)
  pipeline.py     the run loop             repository.py, pg_repository.py   storage (JSON file or Postgres)
  embeddings.py   embeddings               agent.py, agent_tools.py          the chat agent and its tools
                                           mcp_server.py                     the same tools over MCP (/mcp)
  api.py          FastAPI app              notify.py    the Discord digest
  apply.py        CV, cover note, claim check              cli.py            the `jobagent` command
  ats.py          ATS keyword matching     dedupe.py    the same job from two sources
web/            React dashboard (Vite, TypeScript)
migrations/     Alembic          tests/       pytest, fixtures, fake HTTP
docs/           context, architecture, stage plans, the how-to guide
Dockerfile  docker-compose.yml  render.yaml  .github/workflows/  (CI and the daily run)
```

## Known gaps and what I'd improve next

- **Commute times are my own rough estimates** in `config.json`, and most postings are in São Paulo city, so that one
  number decides many verdicts. Real travel times would be better.
- **Duplicates are matched by title and company only.** A job reworded between two sources is kept twice. Greenhouse
  dates mean "last updated", not "first posted".
- **The CV is in Portuguese only.** An English version is planned.
- **The daily trigger depends on a third-party cron service** and a token that expires; the GitHub schedule is only a
  slow backup.
- **The retrieval questions were written from the same fields the embedded text contains,** which favours it.
- **One shared password** protects the hosted dashboard; real user accounts would be the next step, along with
  logging LLM calls and cost per run on the dashboard.
