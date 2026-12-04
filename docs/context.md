# Project context: why this exists, what Jhonne wants, and what was decided

This file carries what was discussed in the planning chat, so Claude Code does not need the chat history.
Statements marked **(he said)** come from Jhonne directly. Statements marked **(suggested)** were proposed by Claude
in the chat and accepted or not yet challenged. If something here is wrong or outdated, fix it and tell him.

## Who and why
- Jhonne Guerra dos Anjos, lives in Diadema (SP, Brazil). Finishes Análise e Desenvolvimento de Sistemas (Anhanguera) in **December 2026**. Has worked as a demarcation painter since 2016 and built his employer's website as a paid freelance project. He is looking for his **first developer job**: junior full-stack, backend or frontend, **on-site or hybrid** (he said), max commute about **1 hour** from Diadema (he said). Remote jobs should also appear in the results (he said). English is fluent.
- He keeps several CV versions (Python/AI-focused and web/backend-focused), and has LinkedIn, GitHub and a portfolio site.
- This tool has **two purposes**: (1) actually help his job search now; (2) be a flagship **portfolio project** that shows a real stack, tests, data skills and AI/RAG without being too advanced for a junior.

## What the tool should do (he said)
- Find job posts **that few people have found** (fresh, from public sources and company boards, not just the big aggregators).
- **Filter out** postings he is not qualified for (seniority, years required, stack with no overlap) and ones that are **too far away**.
- Show results on a **web page** (dashboard).
- **Prepare** applications (tailored CV + cover note) but **never apply for him**. Reason: LinkedIn and similar sites restrict accounts that use automation, and each application should be read by him before it goes out.
- Later: an AI agent he can chat with about the postings and the market ("what's new that fits me?", "which skill am I missing most?"), plus data analysis of the job market (skills in demand, remote vs on-site, etc.).

## Constraints and preferences
- **Cost-sensitive (he said).** A cloud server cost worries him, including AWS EC2. It runs on his **own Linux machine** with Docker Compose. A public demo, if ever built, uses sample data and the mock LLM only.
- **Real stack, not toys (he said):** not plain JS + cron + JSON files forever, and not another generic Next.js project (already on his CV). Built in stages.
- **Comfortable with:** Python, FastAPI, ChromaDB or Pinecone, OpenAI embeddings, LangChain, React. Also Node/TypeScript, Docker, GitHub Actions, PostgreSQL, MongoDB.
- **Advanced RAG is too advanced for a junior (he said):** no rerankers, no hybrid-search research, no full evaluation harness. A small retrieval check (20 to 30 questions) is the ceiling.
- **Wants data-adjacent Python skills visible (he said):** pandas, SQL, EDA, charts, reproducible notebooks.
- **Keep it simple (he said):** when scheduling came up he said "let's keep it simple" and dropped Redis/Celery. Earlier he had also questioned running SvelteKit and Fastify together (two servers doing overlapping jobs). Do not add moving parts without a reason that he can explain in an interview.
- **He is a junior and must be able to explain every part.** Prefer small modules, plain functions, injected dependencies, and a comment that says *why*.
- **He wants as little back-and-forth with the chat as possible.** Put decisions, rationale and plans in these docs. When something is undecided, ask him in Claude Code, record the answer here.

## How we got here (short history)
1. **Job search chat.** He asked for help finding a developer job, then said he wanted an agent to find postings, filter them and prepare applications. Claude built a **JavaScript v0** (collect from GitHub-issue job repos `backend-br/vagas` and `frontendbr/vagas`, optional Greenhouse/Lever/Ashby company boards and an experimental Gupy adapter; LLM extraction; hard rules; scoring; CV + cover-note drafting with a claim check; a local web page; 31 tests). A TypeScript rewrite was planned (Fastify, Postgres/Drizzle, BullMQ/Redis, SvelteKit or Next.js) but not started.
2. **Project ideas chat (this one).** He asked for AI/RAG/Python project ideas. Claude listed ideas; he picked the **job market analyzer** and asked to turn it into an agent like the job-agent. Python vs TypeScript was discussed; he chose **Python** (it adds range next to a TypeScript-heavy portfolio and shows data/AI skills).
3. **Stage 1 built.** The v0 logic was ported to Python and checked against v0: on the 7-posting fixture, every verdict, reason, flag and score matched. Delivered as `job-agent-py` (34 tests, mypy strict, ruff clean).

## Decisions and why (also the rejected options)
| Decision | Why | Rejected / not chosen |
|---|---|---|
| **Python** for the rewrite | Adds range (portfolio is mostly JS/TS); fits data + AI roles; reuses the v0 logic | TypeScript rewrite (small gain over the working v0) |
| **PostgreSQL + pgvector as the single database** (normal data and embeddings) | One system; filters and similarity search in one SQL query; no sync between stores; one backup | SQLite + Chroma (two stores to keep in sync). Claude first suggested SQLite for a single user, then changed the advice once pgvector made one database simpler. Pinecone (managed, costs, not needed at this scale) |
| **No Redis / Celery**; cron or APScheduler | He asked to keep it simple; one daily run | Celery + Beat + Redis (legitimate, three extra services; can wrap the same functions later) |
| **Local Docker Compose only** | Cost worry; single user | AWS EC2 (risk of bills). GitHub Actions scheduled runs are a poor fit with a local database (no persistence) |
| **FastAPI + React**, one backend and one frontend | Known stack; avoids the two-server overlap he questioned | SvelteKit + Fastify together |
| **LangChain** for the agent | He is more familiar with it (he said) | Writing the agent loop by hand. Claude had suggested direct retrieval code instead of LangChain for the RAG part; either is fine inside the retrieval tool, LangChain orchestrates the tool-calling |
| **Agent never sends anything** | Account risk, honesty, control | Auto-apply, browser automation of job sites, LinkedIn scraping |
| **`master.json` is the only source of facts** for CVs and notes | Prevents invented experience | LLM free-writing from the posting |
| **Round half up** in the score | v0 (JavaScript `Math.round`) rounded halves up; Python's `round()` goes to even | Python `round()` |
| **Sources: role-based, free only** (GitHub job repos, plus company boards Claude found and put in the watchlist, since he does not care which company) | He wants jobs by role, not by company (he said); cost-sensitive | **Indeed** (no public search API, scraping forbidden). **Adzuna** (checked 2026-12-02: full API access needs a card and a paid plan; only 25 free test calls). **Gupy** (checked 2026-12-02: the candidate terms, last updated 2021-04-19, section 10, forbid "aggregating, copying or duplicating parts of the GUPY platform ... including expired job opportunities"; the adapter stays disabled) |
| **Stage 2 answers (he said, 2026-12-02)**: OpenAI `text-embedding-3-small` for embeddings; OK to add sqlalchemy, alembic, psycopg, pgvector, pandas, jupyter | He already has an OpenAI key; cheap at this volume | - |
| **Stage 3 answers (he said, 2026-12-02)**: runs stay CLI/cron only (no `POST /runs`); no `applied` state for now; OK to add fastapi, uvicorn, httpx (dev; swapped for its successor `httpx2`, which Starlette 1.x asks for) | Keep it simple: the API reads and edits stored jobs, collection stays a separate command | Running the pipeline inside the API as a background task |
| **Stage 4 answers (he said, 2026-12-02)**: `gpt-4o-mini` for the agent AND for drafting cover notes; OK to add langchain + langchain-openai; Claude drafts the 20-30 retrieval questions from his stored postings and he reviews them. Monthly budget: **US$5** (also set as the OpenAI account limit) | One cheap model and one key keep cost and setup simple | A stronger model for drafting |
| **Stage 5 answers (he said, 2026-12-02)**: Recharts; no per-job notes; OK to add react, react-dom, react-router, @tanstack/react-query, recharts and dev tools (vite, typescript, eslint, vitest, @testing-library/react, openapi-typescript); Tailwind CSS + daisyUI with the **coffee** theme | His choice of look; daisyUI gives ready components on top of Tailwind | Plain CSS; per-job notes (would need a migration) |
| **Stage 6 answers (he said, 2026-12-04)**: FastAPI serves the built dashboard (one container); daily run at **08:00**, collect then embed; PDF CV = print from the browser (no PDF library); repo stays **private for now**, but he wants a **public demo later to showcase the project on LinkedIn** | One container is simpler to run and explain; embedding is cheap; no system packages for PDF | A separate nginx container; WeasyPrint `jobagent cv --pdf`. The public demo and the history clean-up (stages.md step 8) are deferred, not dropped |
| **Frontend toolchain (stage 5, Claude, explained to him)**: TypeScript 5.9 instead of the template's 7; oxlint (the template's linter) instead of ESLint | openapi-typescript does not support TypeScript 7 yet, and generated API types matter more than the newest compiler; oxlint fills ESLint's role with fewer dependencies | TypeScript 7 with hand-written API types (would drift from the backend); adding ESLint on top |
| **stdlib `urllib` behind an `HttpClient` interface** | `httpx` could not be installed in the build sandbox; the interface makes it swappable | Hard-coding a client |

## Out of scope
Auto-applying; scraping LinkedIn or other sites that forbid it; hosting his real profile publicly; advanced RAG (reranking, hybrid search, full evaluation harness); a mobile app; multi-user accounts.

## Portfolio positioning (suggested)
Existing portfolio (see `master.json`): Planets Express (Node REST API with tests, Docker, CI/CD, AWS), Pong Multiplayer (Socket.io), microservicesTs, a face-recognition app, Lina (AI-assisted full-stack chatbot), a RAG app over PDFs (Python, LangChain, Pinecone, Streamlit), a meal planner. This project adds: Python backend, Postgres + pgvector, pandas analysis, an agent with guardrails, a React dashboard, and a story he can tell honestly in interviews:
"I built a tool for my own job search. It started as a working JavaScript version, I ported it to Python with tests and checked the behaviour matched, then added a database, an API, analysis and an agent."
Label AI-assisted code honestly in the README.

## Truthfulness rules for anything written about him
Never state experience he doesn't have. He has **no professional developer job yet**; the only paid dev work is the freelance website. Do not add skills to `master.json` (for example Kubernetes) unless he confirms he can defend them in an interview.
