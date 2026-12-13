# DISHA AI

A personal CA that works from the bank statements you upload. No bank login, no payment access, no Redis.

    disha-app/
      backend/    FastAPI + LangGraph, five agents, PostgreSQL (Neon) only
      frontend/   Next.js (JavaScript), one page per agent

## Agents and pages

| Agent | Page | Backend |
|-------|------|---------|
| Customer Acquisition | /profile, /acquisition | disha/graph.py, ingestion.py |
| Financial Wellness | /wellness, /ask | disha/wellness/ |
| Life Event Intelligence | /life-events | disha/life/ |
| Fraud & Trust | /fraud-trust | disha/trust/ |
| Engagement | /engagement | disha/engage/ |
| Orchestrator | runs after every upload | disha/pipeline.py |
| Approvals and audit | /approvals | plans + audit_log |

## 1. Database (Neon)

1. Create a Neon project and put its connection string in `backend/.env` as `DATABASE_URL`. Every profile, statement, plan and change is stored there and read back from there.
2. Tables are created automatically on first start. If your network blocks port 5432, DISHA talks to Neon over HTTPS (port 443) instead. It decides at start-up (`DISHA_DB_TRANSPORT=https` or `tcp` forces one). The start-up line says which one is in use.
3. With `DATABASE_URL` set there is never a silent fall back to a local file. If Neon cannot be reached the app stops with the reason, so your data is never split across two places. Without `DATABASE_URL` (quick local tries only) one file, `backend/data/disha.db`, is used.
4. Over HTTPS, paused agent runs are kept in memory, and knowledge search uses Postgres full-text search.

Tables (24): users, consents, profiles, expense_items, salary_history, statements, transactions, events, monthly_plans, plan_reviews, plans, registry_entries, trust_checks, fraud_alerts, notifications, goals, user_settings, audit_log, chat_messages, rate_limits, knowledge_chunks, plus LangGraph's checkpoints, checkpoint_writes, checkpoint_blobs, checkpoint_migrations.

What replaces Redis:

| Need | Where it lives |
|------|----------------|
| Chat memory | `chat_messages` |
| Rate limits (ask, upload, login, trust) | `rate_limits`, one upsert per request |
| Paused agent runs (missing month) | LangGraph `PostgresSaver` |
| Daily job lock | Postgres advisory lock |
| De-duplication | UNIQUE keys on notifications, events, alerts, transactions, statements |
| Cache | none; every number is computed on request |

## 2. Run the backend

    cd backend
    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env                       # fill DATABASE_URL and JWT_SECRET
    export $(grep -v '^#' .env | xargs)
    uvicorn disha.api:app --port 8000

## 3. Run the frontend

    cd frontend
    cp .env.example .env.local                 # NEXT_PUBLIC_API_URL=http://localhost:8000
    npm install
    npm run dev                                # http://localhost:3000

Sign up, fill the profile, add statements (CSV, Excel, or a PDF with a ruled table). Each upload runs fraud scan, life events, last month's plan review, next month's plan and nudges.

## 4. Integrations

| Integration | How to turn it on |
|-------------|-------------------|
| Ask the CA (required) | `GEMINI_API_KEY` (free tier works; `GEMINI_MODEL` default gemini-3.8-flash) or `OPENAI_API_KEY`. The model calls tools that read your profile, statements, plans and alerts, runs the EMI/SIP maths, and writes every reply itself. No fixed replies |
| Neon API | `NEON_API_KEY` (+ optional `NEON_PROJECT_ID`): if `DATABASE_URL` is empty the connection string is fetched from Neon |
| pgvector search | `OPENAI_API_KEY` with pgvector enabled embeds the knowledge notes (`EMBEDDING_MODEL`) |
| Email | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`. Urgent nudges are emailed; users can opt in to every update |
| PDF statements | built in (pdfplumber) |
| Daily job | cron calls `POST /jobs/daily` with header `X-Job-Token: $DISHA_JOB_TOKEN`, or run `python -m disha.jobs` |

## 5. Tests

    cd backend
    pip install -r requirements-dev.txt
    pytest -q                                                    # SQLite
    DISHA_TEST_DSN=postgresql://user:pass@host:5432/db pytest -q # PostgreSQL, each test in its own schema

## 6. Deploy

Backend on any host that runs a Python web process (Render, Railway, Fly) with the env vars from `.env.example`; frontend on Vercel with `NEXT_PUBLIC_API_URL` set to the backend URL and `DISHA_ORIGINS` on the backend set to the frontend URL. Set a long random `JWT_SECRET`.

## Honest limits

- Auth is email and password with a 7 day token kept in browser storage. Add email verification and password reset before real users.
- Thresholds (6-month emergency fund, 40% EMI limit, fraud rules) are rules of thumb in `disha/config.py`.
- `registry_entries` is a starter list. Verify every row and set `verified_on` before launch. The trust agent finds red flags and never says "safe".
- PDF parsing works for statements with ruled tables. Scanned or password-protected PDFs are refused with a message.
- The pgvector search path and the SMTP and OpenAI integrations are written but were not exercised here (no pgvector, SMTP server or API key in the test environment). Everything else is covered by 101 passing tests on PostgreSQL 16 and a browser run of the full flow.
- Educational guidance, not regulated financial advice.
