# Natural Language to SQL – AI Database Query Assistant

Ask a PostgreSQL database a question in plain English. An LLM drafts the SQL, the application checks
it independently, runs it with read-only access, explains it, and shows the result as a table or chart.

The main idea: **the LLM only proposes SQL. Ordinary code decides whether it may run.**

![Dashboard with SQL, its explanation and a bar chart of revenue by category](docs/images/dashboard.png)

> **Not measured yet: how often a real LLM answers correctly.** That needs an API key. The Anthropic
> provider is tested against simulated API replies only. Everything around the LLM is built, tested
> and measured. By default, a free offline mock provider is used, which only previews a table.

## Features

- **Knows the database.** Reads tables, columns, types, keys and relationships by itself. No table
  name is hardcoded.
- **Sends the LLM only what it needs.** Picks the tables that matter for the question. Rows are never
  sent.
- **Checks every query.** Parses SQL into a syntax tree and allows one read-only statement on known
  tables. Everything not explicitly allowed is refused.
- **Runs it safely.** Read-only role, 10-second timeout, at most 500 rows and 5 MB.
- **Corrects mistakes.** Sends an unknown column or a wrong type back to the LLM, at most twice.
- **Explains the SQL** in plain English. The text comes from the query itself, not from the LLM, so it
  describes what really runs.
- **Dashboard.** Edit SQL, sort and page through results, show a chart if one suits, download CSV, and
  reopen or rerun earlier queries.

| A `DELETE` hidden inside a `SELECT` is refused | Dates become a line chart |
|---|---|
| ![Rejected SQL with two reasons](docs/images/rejected.png) | ![Line chart of revenue by month](docs/images/line-chart.png) |

The SQL in these pictures was typed by hand, because no LLM was connected. Numbers follow the
region set on your computer, here India. There is also a [phone layout](docs/images/phone.png).

## How it works

```mermaid
flowchart TD
    Q([Question in plain English]) --> SR[Pick the relevant tables]
    SI[Schema inspector] -->|structure, never rows| SR
    SR --> LLM[LLM drafts SQL]
    LLM -->|untrusted SQL| VAL{SQL validator}
    VAL -->|fixable mistake, at most twice| LLM
    VAL -->|refused| NO([Reasons are shown])
    VAL -->|approved| SHOW[SQL and explanation are shown]
    SHOW -->|user clicks Execute, SQL is checked again| EX[Query executor]
    EX -->|read-only role| DB[(PostgreSQL)]
    DB --> RES([Table, chart, CSV])
```

[architecture.md](docs/architecture.md) explains each part, the alternatives and the trade-offs.

## Technology

| Part | Technology |
|---|---|
| Backend | Python, FastAPI, Pydantic, SQLAlchemy |
| SQL checking | SQLGlot, and PostgreSQL's planner |
| LLM | Anthropic SDK behind a small provider interface |
| Databases | PostgreSQL 17 |
| Frontend | React, Vite, Tailwind CSS, Recharts |
| Tests | Pytest, Vitest. Pandas for the evaluation reports |
| Delivery | Docker Compose, nginx |

## Start with Docker

You need only [Docker Desktop](https://www.docker.com/products/docker-desktop/). The commands are for
Windows PowerShell. Run them in the project's folder.

1. Create the settings file:

   ```powershell
   Copy-Item .env.example .env
   ```

2. Open `.env` and replace each `change-me` with a different password of letters and digits.

3. Build and start everything. The first time takes a few minutes, mostly for downloads:

   ```powershell
   docker compose up -d --build --wait
   ```

4. Open <http://localhost:3000>.

A sample database with customers, orders, products and employees is created on the first start. All
of its data is fictional.

Stop everything and keep the data:

```powershell
docker compose down
```

## Settings

All settings are in `.env`, and [.env.example](.env.example) describes each one. After a change, run
the start command again.

| Setting | Default | Meaning |
|---|---|---|
| `WEB_PORT` | `3000` | Port of the dashboard with Docker |
| `LLM_PROVIDER` | `mock` | `mock` or `anthropic` |
| `ANTHROPIC_API_KEY` | empty | Needed for `anthropic` |
| `ANTHROPIC_MODEL` | `claude-opus-5-6` | The model that writes the SQL |
| `MAX_SQL_CORRECTIONS` | `2` | How often the LLM may correct its SQL |
| `QUERY_TIMEOUT_SECONDS` | `10` | Longest time for a query |
| `MAX_RESULT_ROWS` | `500` | Most rows returned |
| `TARGET_DB_*` | sample database | The database to ask about |
| `APP_DB_*` | `nl2sql_app` | Where the query history is stored |

### Get real answers from an LLM

```text
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=your key
```

Anthropic bills API usage separately from a Claude subscription. One question costs one to three
calls. [security.md](docs/security.md#what-is-sent-to-the-llm-provider) lists what is sent.

### Use your own database

Start the backend directly, as described under [Development](#development), and set `TARGET_DB_*`.
With Docker, also change `TARGET_DB_HOST` and `TARGET_DB_PORT` in `docker-compose.yml`. Create a
role that can only read, as [03_access.sql](database/init/03_access.sql) and
[04_limits.sql](database/init/04_limits.sql) do. This has been tested with the sample database only.

## Example questions

These show what the application is meant to produce. The SQL is the **known-good answer from the
test set, written by hand, not the output of an LLM**.

**Show the top 10 customers by total purchase amount.**

```sql
SELECT c.customer_name, SUM(oi.quantity * oi.unit_price) AS total
FROM customers c
JOIN orders o ON o.customer_id = c.customer_id
JOIN order_items oi ON oi.order_id = o.order_id
GROUP BY c.customer_id, c.customer_name
ORDER BY total DESC
LIMIT 10
```

**Which department has the highest average salary?**

```sql
SELECT d.department_name, ROUND(AVG(e.salary), 2) AS average_salary
FROM departments d
JOIN employees e ON e.department_id = d.department_id
GROUP BY d.department_name
ORDER BY average_salary DESC
LIMIT 1
```

**Find customers who have never placed an order.**

```sql
SELECT c.customer_name
FROM customers c
LEFT JOIN orders o ON o.customer_id = c.customer_id
WHERE o.order_id IS NULL
```

You can paste any of them into the SQL box and run it. All 61 test questions are in
[questions.py](backend/evaluation/questions.py).

## Results

Measured without an LLM. [Method, details and limits](docs/evaluation.md).

| Check | Result |
|---|---|
| New attacks stopped by the SQL validator | 70 of 70 |
| Correct SQL refused by the validator | 0 of 60 |
| Questions where the LLM is shown every table it needs | 45 of 46, then 46 of 46 after a fix |
| Known-good SQL that gives the right result through the whole application | 61 of 61 |
| Time the application adds, from question to rows (median) | 14 ms |
| **Correct answers from a real LLM** | **Not measured yet** |

## Security

- The validator allows only what is on a list, and checks its own rewritten SQL a second time.
- PostgreSQL refuses writes on its own, even if the validator were wrong.
- Requests from other websites are refused.
- Passwords and API keys stay on the server and are masked in logs.

**This is a tool for one computer, not a public service.** It has no login, rate limits or HTTPS.
Everyone who can open it can read every table that its role can read. An LLM can also write SQL that
is safe but answers the wrong question, so read the explanation before you trust a result.
[security.md](docs/security.md) has the threat model, the tests and the known limits.

## Development

Requires Python 3.11 or newer, a current Node.js LTS release and Docker Desktop. Developed with
Python 3.14 and Node.js 24. Run every command in the project's folder, after steps 1 and 2 above.

```powershell
python -m venv backend\.venv
```
```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
```
```powershell
npm.cmd --prefix frontend install
```

Start only the database in Docker:

```powershell
docker compose up -d --wait postgres
```

Start the backend, which reloads after each change:

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --reload-dir backend\app
```

Start the frontend in a second terminal, then open <http://localhost:5173>:

```powershell
npm.cmd --prefix frontend run dev
```

Interactive API documentation is at <http://127.0.0.1:8000/docs>.

### Tests

```powershell
backend\.venv\Scripts\python.exe -m pytest backend
```
```powershell
npm.cmd --prefix frontend test
```
```powershell
npm.cmd --prefix frontend run lint
```

The integration tests need the PostgreSQL container and use only `company_test_db`. To run the other
tests without Docker, add `-m "not integration"`.

Attack the SQL validator with random queries, judged by PostgreSQL's planner:

```powershell
Push-Location backend; .venv\Scripts\python.exe -m tests.fuzz_validator --seconds 30; Pop-Location
```

Grade the application on the 61 questions, without an LLM or any cost:

```powershell
Push-Location backend; .venv\Scripts\python.exe -m evaluation.run --provider reference; Pop-Location
```

## Documentation

- [Architecture and design decisions](docs/architecture.md)
- [API reference](docs/api.md)
- [Database, roles and sample data](docs/database.md)
- [Security design and limits](docs/security.md)
- [Evaluation: method and results](docs/evaluation.md)

## Possible next steps

None of these is built yet:

- Measure the accuracy of a real LLM with the existing test set.
- Run the tests automatically on every push.
- Follow-up questions that build on the last one.
- Search the schema by meaning, for databases with many tables.
- Login and rate limits, which a shared server would need.
- More LLM providers, and other databases such as MySQL.
