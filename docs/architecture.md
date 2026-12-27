# Architecture

> **Status:** Phase 1 is built (React app, FastAPI app, health check). Everything
> marked with a later phase below is the design, not working code.

## Core idea

The LLM only *proposes* SQL. Ordinary, deterministic code decides whether that
SQL may run. Text from a language model is treated like any other untrusted input.

```mermaid
flowchart LR
    UI[React UI] -->|REST /api| API[FastAPI]
    API --> SR[Schema retrieval]
    SI[Schema inspector] --> SR
    SR --> PB[Prompt builder]
    PB --> LLM[LLM provider]
    LLM -->|untrusted SQL| VAL[SQLGlot validator]
    VAL -->|rejected| API
    VAL -->|approved| EX[Query executor]
    EX -->|read-only role| TDB[(Target PostgreSQL)]
    SI -->|metadata only| TDB
    API --> HDB[(Application database)]
```

## How a question becomes a result

| Step | Component | What it does | Phase |
|---|---|---|---|
| 1 | Schema inspector | Reads tables, columns, types and keys. Never reads rows. | 2 |
| 2 | Schema retrieval | Picks only the tables relevant to the question. | 3 |
| 3 | Prompt builder | Combines the question, schema, dialect and rules. | 3 |
| 4 | LLM provider | Returns candidate SQL. Swappable: Anthropic, OpenAI or mock. | 3 |
| 5 | SQL validator | Parses SQL into a syntax tree; allows one read-only statement. | 4 |
| 6 | Query executor | Runs approved SQL with a timeout and row limit. | 5 |
| 7 | Query explainer | Describes the query in plain English. | 5 |
| 8 | Query history | Saves the question, SQL, status and timing, not the rows. | 6 |

## Two separate databases

- **Target database:** the data being asked about. Accessed with a read-only role.
- **Application database:** this app's own data, such as query history. Needs write access.

Keeping them apart means the connection that runs generated SQL never needs write
permission.

## Defence in depth

No single layer is assumed to be perfect:

1. The validator rejects anything that is not one read-only statement.
2. The PostgreSQL role has no write privileges, so a validator bug alone cannot change data.
3. Timeouts and row limits contain queries that are valid but expensive.

## Phase 1 decisions

**Vite proxy instead of CORS.** The browser only talks to Vite, which forwards
`/api` to FastAPI. Requests are same-origin, so the backend needs no CORS rules.
The alternative, CORS middleware, is needed only if the two are served from
different origins. The trade-off is that production needs a reverse proxy (Phase 9).

**Application factory.** `create_app()` builds the FastAPI app, so each test gets
its own instance and can override settings.

**Typed settings.** `pydantic-settings` checks configuration at startup. A bad
value such as `APP_ENV=banana` stops the app immediately instead of failing later.

**Liveness only.** `/api/health` does not contact PostgreSQL. A database outage
should not look like the API is down. Database status gets its own check in Phase 2.

## Folder structure

Files are created in the phase that needs them, so there are no empty placeholders.

```text
backend/
  app/
    main.py               application factory
    config.py             typed settings
    version.py            application version
    api/routes.py         /api router and health check
    api/schemas.py        request and response models
    database/             connection, schema inspector      (Phase 2)
    llm/                  providers, prompts, generator     (Phase 3)
    services/             retrieval, validator, executor    (Phases 3-5)
    repositories/         query history                     (Phase 6)
  tests/
frontend/
  src/
    App.jsx               page layout
    components/           UI pieces
    hooks/                React state logic
    services/api.js       all HTTP calls
docs/
```
