# Architecture

> **Status:** Phases 1 to 8 are built: the backend, the React dashboard and the evaluation.
> Accuracy with a real LLM is [not measured yet](evaluation.md).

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
    VAL -->|fixable mistake, at most twice| PB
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
| 4 | LLM provider | Returns candidate SQL. Swappable: Anthropic or mock so far. | 3 |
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

## Phase 8 decisions

**Answers are graded by their result.** Comparing SQL text would mark correct queries as wrong.
Comparing only whether SQL runs would mark wrong ones as correct.

**The test set has wrong answers too.** A grader that accepts everything would also give full
marks. Each likely mistake that it refuses is evidence that a pass means something.

**Known-good SQL can stand in for the LLM.** With this `reference` provider, everything except the
LLM is tested, for free. If it fails, the fault is in the application or the test set.

**Linked tables are followed through a junction table.** `order_items` only means something with
both `orders` and `products`. Adding the word "laptop" to a list would have fixed one question;
this rule works for any database.

**Requests are checked for where they come from.** A server on `127.0.0.1` is still reachable by
every website the user visits, through their browser. See [security.md](security.md).

**The Anthropic SDK is loaded only when it is used.** This cut the start from 4.2 to 1.0 seconds.

**Pandas is used for the evaluation only.** Summaries by category and percentiles are what it is
good at. It is not installed with the application itself.

## Phase 7 decisions

**What is on screen always belongs together.** The "valid" mark and the explanation apply to
one exact text. They disappear as soon as the SQL is edited, and older results are labelled.
A new question clears the old SQL, which could otherwise look like its answer.

**A newer request cancels the older one.** An LLM reply can take a long time. If the user
opens a history entry meanwhile, the late reply is dropped.

**The browser decides nothing about safety.** Its Execute button is disabled for rejected
SQL, but only as a convenience. The server validates every query again.

**Edited SQL is saved without the question.** Under the old question it could look like the
answer to it. The trade-off is that a small correction loses its link to the question.

**A chart is offered only if it would be honest.** The result needs one label column without
repeats and a real measure, so IDs are never drawn. Dates become a line on a true time scale,
and up to 20 categories become bars. Every axis starts at zero. There are no pie charts,
because bars show the same comparison more exactly.

**Plain React state, no state library.** One hook holds the question, SQL and result. Redux
or TanStack Query would add concepts without removing much code at this size.

**Sorting and paging happen in the browser.** At most 500 rows are loaded, so another query
would only be slower. The page says so when rows are missing.

**The chart library loads on demand.** It is almost twice the size of the rest of the app.

## Phase 6 decisions

**One service joins the steps.** `query_service.py` knows the order: draft, check, correct,
run, save. The endpoints only translate HTTP, and no step knows about the others.

**The LLM gets a second try only for fixable mistakes.** An unknown column is a slip. A
`DELETE` is not, so it ends the attempt. The loop also ends when the LLM repeats itself,
because another try would cost money and change nothing.

**PostgreSQL plans the query before anyone sees it.** The validator checks names but not
types. `EXPLAIN` finds the remaining mistakes without running the query, early enough for
the LLM to fix them.

**SQL is corrected only while answering a question, never while running it.** What runs is
what the user approved. The alternative, repairing failed queries on the fly, could return
the answer to a different question.

**The history has its own database and role.** The role that runs generated SQL cannot open
the history, and the history's role cannot open the target database.

**Saving is optional, reading is not.** A query succeeds even if its history cannot be saved.
The trade-off is that entries can be missing after an outage.

**Runs are not overwritten.** The first run completes the question's entry and later runs add
entries. One `UPDATE` both checks and claims the entry, so two simultaneous runs cannot both
take it.

**No migration tool yet.** There is one table, created on first use. Alembic becomes worth
its setup once that table has to change.

## Phase 5 decisions

**The executor takes the validator's result, not a string.** That makes it hard to send
unchecked SQL to the database by mistake. The endpoint validates every time, because a
request cannot prove that its SQL was checked before.

**PostgreSQL measures the result before sending it.** A row limit does not limit size: one
row from the sample data reached 250 MB. The executor wraps the query so that PostgreSQL
adds up the size and sends the rows only if they fit.

**Dates and intervals stay as PostgreSQL's text.** The driver turns "1 year 2 mons" into
426 days and fails on the date `infinity`. JSON has no date type anyway.

**Explanations come from the SQL, not from the LLM.** An LLM tends to describe the query it
meant to write, which hides mistakes. This way is also free and works offline. The trade-off
is stiffer wording, and unusual parts are shown as SQL.

**Error messages are chosen by error code.** PostgreSQL's text is passed on only when it is
about the query. Errors about data can quote the data, so those get a fixed message.

**No Pandas so far.** Rows go straight from the driver to JSON. Pandas would turn whole
numbers with gaps into decimals, and adds a large dependency for no benefit here.

## Phase 4 decisions

**Allowlists, not blocklists.** Every node in the syntax tree, every function and every
cast type must be on a list in `sql_rules.py`. Something nobody thought of is rejected by
default. The trade-off is that harmless but unlisted SQL is rejected too.

**The checked tree is what runs.** The validator writes new SQL from the tree instead of
passing on the LLM's text. Comments and odd formatting are gone, table names carry their
schema, and unusual names are quoted. The new text is then checked again.

**CTE names follow PostgreSQL's scoping rules.** Collecting all CTE names in one list would
let a CTE in a subquery make a hidden table outside it look harmless.

**Rejected SQL returns HTTP 200.** The request to check it succeeded. This lets the
interface show the reasons like any other result.

**SQLGlot instead of PostgreSQL's own parser.** `pglast` wraps the real parser, so the two
could never disagree about a query. SQLGlot is pure Python, installs easily, supports other
databases later and can rewrite queries. The cost is that the two can disagree, which is
why the fuzzer described in [security.md](security.md) exists.

## Phase 3 decisions

**Keyword retrieval, not embeddings.** Tables are scored by matching words in the
question to table names, column names, enum values and comments. Foreign keys then supply
the tables needed for joins. It is fast, free, repeatable and easy to explain. The
trade-off is that it knows only the synonyms in `vocabulary.py`.

**Retrieval leans towards too many tables.** An extra table costs a few tokens, but a
missing one makes the question impossible to answer. When a word matches nothing, the
directly linked tables are added.

**All columns of a chosen table are sent.** Dropping columns saves little and risks
removing one that a join or filter needs.

**Providers share one small interface.** `LLMProvider` has a single method, and only
`factory.py` knows which providers exist. Adding OpenAI means one new file and one new
line there.

**Structured output, not text parsing.** The model must return JSON with an `outcome`,
`sql` and `message`. This gives it a proper way to ask a question or decline, instead of
inventing a query.

**The reason the model stopped is checked before its text.** Refused and cut-off replies
arrive as successful HTTP responses, so the text alone cannot be trusted.

**The mock provider is the default.** Nothing costs money until it is switched on. The mock
does not understand questions and says so in every reply.

### Measured retrieval results

"Correct" means every table the answer needs was selected. The questions are in
`backend/tests/retrieval_cases.py` and use the sample database.

| Question set | Correct | Extra tables |
|---|---|---|
| From the project brief | 7 of 7 | 2 |
| Used for tuning the rules | 15 of 16 | 22 |
| Held out: written before the first run, never tuned on | 11 of 12 | 19 |

The held-out result is the fairest estimate, but it is small and covers one database. The
two misses are kept in the test suite as known failures. **This measures table selection
only. The quality of generated SQL has not been measured yet; that is Phase 8.**

## Phase 2 decisions

**The app logs in as a read-only role, not the admin.** Even if later validation has a
bug, PostgreSQL itself refuses writes. See [database.md](database.md) for the roles.

**Settings come from the server, not the browser.** Accepting a host and password over
the API would let callers point the server at other machines. The trade-off is that
changing the target database means editing `.env` and restarting.

**SQLAlchemy's inspector instead of hand-written catalog queries.** It already handles
composite keys, enums and comments. One custom query is added, because the inspector
does not check permissions: it hides tables the role cannot read.

**A time-limited cache instead of change detection.** Detecting schema changes would
cost about as much as reading the schema again. A 5-minute cache plus a manual refresh
is simpler. The trade-off is that a change can go unnoticed for up to 5 minutes.

**Connection failures are translated once.** `Database.connect()` turns driver errors
into `DatabaseUnavailableError`, and one handler turns that into a safe 503 response.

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
should not look like the API is down. `/api/database/status` reports on the database.

## Folder structure

Files are created in the phase that needs them, so there are no empty placeholders.

```text
backend/
  app/
    main.py               application factory
    config.py             typed settings
    version.py            application version
    api/routes.py         /api router and health check
    api/database_routes.py  status, connect and schema endpoints
    api/dependencies.py   shared objects given to routes
    api/schemas.py        request and response models
    errors.py             application errors and safe JSON responses
    database/
      connection.py       connection pool and connection check
      schema_inspector.py reads tables, columns and keys
      schema_cache.py     keeps the schema in memory
      models.py           structure of the schema metadata
    api/query_routes.py   generate, validate, execute and history endpoints
    llm/
      provider.py         the interface every provider follows
      factory.py          picks the provider from settings
      anthropic_provider.py  Claude through the official SDK
      mock_provider.py    offline stand-in
      prompt_builder.py   instructions, schema and question
      sql_generator.py    runs the steps and times them
    services/
      query_service.py    joins the steps and corrects wrong SQL
      schema_retrieval.py chooses the relevant tables
      vocabulary.py       stopwords, synonyms and word splitting
      sql_validator.py    decides whether SQL may run, and rewrites it
      sql_rules.py        the allowed syntax, functions and types
      query_executor.py   runs validated SQL and converts the result
      query_explainer.py  describes SQL in plain English
    repositories/
      query_history.py    saves and reads earlier queries
  tests/
  evaluation/
    questions.py          61 questions with right and wrong SQL
    attacks.py            70 hostile statements
    grading.py            decides whether two results say the same
    run.py                asks, grades and reports
frontend/
  src/
    App.jsx               page layout
    components/           panels, results table, chart and shared UI pieces
    hooks/
      useWorkspace.js     question, SQL and result, and what a user can do with them
      useHistory.js       earlier queries, page by page
      useConnection.js    database status and schema
    lib/                  CSV, sorting and chart choice, without React
    services/api.js       all HTTP calls
    test/setup.js         stand-ins for browser features missing in tests
database/init/            sample tables, data and roles
docker-compose.yml        PostgreSQL container
docs/
```
