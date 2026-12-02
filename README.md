# job-agent (Python)

Collects junior developer postings from public sources, extracts the requirements with an LLM, filters out
what doesn't fit you (stack, seniority, distance, location rules), and **prepares** a tailored CV and cover note
for the ones that do. It never applies for you.

This is stage 1 of the Python rewrite: the tested core and a CLI. Later stages add Postgres + pgvector,
FastAPI, a LangChain agent with tools, a React dashboard, and Docker/CI.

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

pytest                          # 35 tests, no network needed
python -m jobagent run --fixture tests/fixtures/issues.json --now 2026-11-27T12:00:00Z   # offline demo
python -m jobagent list                  # best matches first (--status reject to see why jobs were dropped)
python -m jobagent prepare "<job id>"    # writes data/applications/<id>.cover.txt and .cv.html
python -m jobagent run                   # real run: GitHub issues + watchlist.json companies
python -m jobagent probe <company-slug>  # which board (greenhouse / lever / ashby) hosts a company?
```

Without `pip install -e .`, prefix commands with `PYTHONPATH=src`.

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
  apply.py       fact selection, CV HTML, cover note, claim check
  llm.py http.py LLM providers (anthropic | openai | mock) over a small injectable HTTP client
  sources/       github issues, greenhouse/lever/ashby, gupy (experimental, off)
  cli.py         run | list | prepare | probe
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
