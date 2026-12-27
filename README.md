# Natural Language to SQL – AI Database Query Assistant

Ask a PostgreSQL database questions in plain English. The application generates
SQL with an LLM, validates it independently, and runs it with read-only access.

> **Status: in development, Phase 8 of 9 complete.** The application works from question to
> result: it picks the tables a question needs, drafts SQL with an LLM, validates it, runs
> it, explains it and keeps a history, all from a dashboard in the browser. The Anthropic
> provider is tested against simulated API replies, not yet against the live API, so **the
> accuracy of real answers has not been measured yet**.

## Progress

- [x] Phase 1: project setup and health check
- [x] Phase 2: PostgreSQL connection and schema inspector
- [x] Phase 3: LLM integration and SQL generation
- [x] Phase 4: SQL validation and safety
- [x] Phase 5: query execution and explanation
- [x] Phase 6: query history and correction
- [x] Phase 7: frontend dashboard
- [x] Phase 8: testing, evaluation and security review (accuracy with a real LLM still open)
- [ ] Phase 9: Docker and release

## What the dashboard does

- Ask a question and see the SQL, whether it is valid, and what it does in plain English.
- Edit the SQL or write your own, then validate and run it.
- Sort and page through the results, download them as CSV, or show a chart if one suits.
- Reopen or rerun earlier queries, and browse the database's tables.

## Measured so far

Without an LLM, because no API key has been used yet. [Method, details and limits](docs/evaluation.md).

| Check | Result |
|---|---|
| New attacks stopped by the SQL validator | 70 of 70 |
| Correct SQL refused by the validator | 0 of 60 |
| Questions where the LLM is shown every table it needs | 45 of 46, then 46 of 46 after a fix |
| Time the application adds, from question to rows (median) | 14 ms |

## Technology

In use now: Python, FastAPI, Pydantic, SQLAlchemy, PostgreSQL, Anthropic SDK, SQLGlot,
Docker Compose, Pytest, React, Vite, Tailwind CSS, Recharts and Vitest. Pandas is used for the
evaluation reports.

## Setup (Windows PowerShell)

Requires Python 3.11+, a current Node.js LTS release and Docker Desktop. Developed with
Python 3.14 and Node.js 24. Run every command from the repository root.

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
npm.cmd --prefix frontend install
Copy-Item .env.example .env
```

Open `.env` and replace each `change-me` with a different password. Then start
PostgreSQL, which creates the sample data on its first run:

```powershell
docker compose up -d --wait
```

These commands call the virtual environment's Python and `npm.cmd` directly, so
they work even when PowerShell's execution policy blocks `.ps1` scripts.

## Run

Start the backend in one terminal:

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --reload-dir backend\app
```

Start the frontend in a second terminal:

```powershell
npm.cmd --prefix frontend run dev
```

Then open <http://localhost:5173>. API documentation is at <http://127.0.0.1:8000/docs>,
and the inspected schema is at <http://127.0.0.1:8000/api/database/schema>.

To run a query through the API:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/query/execute -Method Post -ContentType application/json -Body '{"sql":"SELECT status, COUNT(*) AS orders FROM orders GROUP BY status"}' | ConvertTo-Json -Depth 5
```

To see earlier queries, newest first:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/query/history | ConvertTo-Json -Depth 5
```

## Choose an LLM provider

The default is `LLM_PROVIDER=mock`. It is free and offline, but it only previews a table
and does not answer questions.

For real answers, edit `.env` and restart the backend:

```text
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=your key
```

API usage is billed by Anthropic, separately from a Claude subscription. One question can
cost up to three calls, because wrong SQL is sent back twice at most. Set
`MAX_SQL_CORRECTIONS=0` to turn that off. `ANTHROPIC_MODEL` selects the model. See [what is sent to the provider](docs/security.md).

## Test

```powershell
backend\.venv\Scripts\python.exe -m pytest backend
```
```powershell
npm.cmd --prefix frontend test
```
```powershell
npm.cmd --prefix frontend run lint
```

The integration tests need the PostgreSQL container and use only `company_test_db`.
To run the unit tests without Docker, add `-m "not integration"`.

To attack the SQL validator with random queries, with PostgreSQL's planner as the judge:

```powershell
Push-Location backend; .venv\Scripts\python.exe -m tests.fuzz_validator --seconds 30; Pop-Location
```

To grade the application on 61 questions with known answers, without an LLM or any cost:

```powershell
Push-Location backend; .venv\Scripts\python.exe -m evaluation.run --provider reference; Pop-Location
```

[evaluation.md](docs/evaluation.md) shows how to measure a real LLM.

## Documentation

- [Architecture and design decisions](docs/architecture.md)
- [API reference](docs/api.md)
- [Database, roles and sample data](docs/database.md)
- [Security design and limits](docs/security.md)
- [Evaluation: method and results](docs/evaluation.md)
