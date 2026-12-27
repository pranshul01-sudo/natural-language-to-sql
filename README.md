# Natural Language to SQL – AI Database Query Assistant

Ask a PostgreSQL database questions in plain English. The application generates
SQL with an LLM, validates it independently, and runs it with read-only access.

> **Status: in development, Phase 1 of 9 complete.** The backend and frontend run
> and communicate. SQL generation, validation and execution are not built yet.

## Progress

- [x] Phase 1: project setup and health check
- [ ] Phase 2: PostgreSQL connection and schema inspector
- [ ] Phase 3: LLM integration and SQL generation
- [ ] Phase 4: SQL validation and safety
- [ ] Phase 5: query execution and explanation
- [ ] Phase 6: query history and correction
- [ ] Phase 7: frontend dashboard
- [ ] Phase 8: testing, evaluation and security review
- [ ] Phase 9: Docker and release

## Technology

In use now: Python, FastAPI, Pydantic, Pytest, React, Vite and Tailwind CSS.
Planned: PostgreSQL, SQLAlchemy, SQLGlot, Pandas, Recharts and Docker.

## Setup (Windows PowerShell)

Requires Python 3.11+ and a current Node.js LTS release. Developed with Python 3.14
and Node.js 24. Run every command from the repository root.

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
npm.cmd --prefix frontend install
Copy-Item .env.example .env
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

Then open <http://localhost:5173>. API documentation is at <http://127.0.0.1:8000/docs>.

## Test

```powershell
backend\.venv\Scripts\python.exe -m pytest backend
npm.cmd --prefix frontend run lint
```

## Documentation

- [Architecture and design decisions](docs/architecture.md)
- [API reference](docs/api.md)
