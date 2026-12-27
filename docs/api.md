# API reference

Base URL: `http://localhost:3000` with Docker, or `http://127.0.0.1:8000` when the backend is started
directly. In the second case, FastAPI also offers interactive documentation at `/docs`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Is the API process running? |
| GET | `/api/database/status` | Is the target database reachable? |
| POST | `/api/database/connect` | Reconnect and reload the schema |
| GET | `/api/database/schema` | Tables, columns, keys and relationships |
| POST | `/api/query/generate` | Draft SQL for a question and check it, without running it |
| POST | `/api/query/validate` | Check SQL without running it |
| POST | `/api/query/execute` | Check SQL, run it and return the rows |
| GET | `/api/query/history` | Earlier queries, newest first |
| GET | `/api/query/history/{id}` | One earlier query |
| POST | `/api/query/history/{id}/run` | Check an earlier query again and run it |

## GET /api/health

Does not check the database, so it returns 200 even when PostgreSQL is down.

```json
{
  "status": "ok",
  "app_name": "Natural Language to SQL",
  "version": "0.9.0",
  "environment": "development"
}
```

## GET /api/database/status

Always returns 200. An offline database is a valid answer, not a failed request.

```json
{ "connected": true, "database": "company_db", "server_version": "17.12", "message": null }
```

When offline, `connected` is `false`, `server_version` is `null` and `message`
explains what to check.

## POST /api/database/connect

Drops pooled connections, reconnects with the server's `TARGET_DB_*` settings and
reloads the schema. Returns the same body as `/status`, or 503 if it cannot connect.

It accepts no host or password. If a browser could supply them, anyone able to reach
the API could make the server connect to other machines.

## GET /api/database/schema

Served from a cache. Add `?refresh=true` to read the database again. Shortened example:

```json
{
  "database": "company_db",
  "tables": [
    {
      "schema_name": "public",
      "name": "orders",
      "columns": [
        {
          "name": "status",
          "data_type": "order_status",
          "nullable": false,
          "is_primary_key": false,
          "enum_values": ["pending", "shipped", "delivered", "cancelled"],
          "comment": null
        }
      ],
      "primary_key": ["order_id"],
      "foreign_keys": [
        {
          "columns": ["customer_id"],
          "referred_schema": "public",
          "referred_table": "customers",
          "referred_columns": ["customer_id"]
        }
      ],
      "unique_constraints": []
    }
  ],
  "inspected_at": "2026-12-27T15:50:00Z",
  "inspection_ms": 33.6,
  "relationships": ["public.orders.customer_id -> public.customers.customer_id"]
}
```

## POST /api/query/generate

Drafts SQL for a question and validates it. **The SQL is not executed.**

Request. The question must be 3 to 500 characters:

```json
{ "question": "Show the top 10 customers by total purchase amount." }
```

Response from the mock provider:

```json
{
  "question": "Show the top 10 customers by total purchase amount.",
  "outcome": "sql",
  "sql": "SELECT customer_id, customer_name, email, city, country\nFROM public.customers\nLIMIT 10;",
  "message": "Mock provider: this only previews the closest table and does not answer the question. ...",
  "tables": [
    { "schema_name": "public", "name": "customers", "reason": "matched" },
    { "schema_name": "public", "name": "orders", "reason": "matched" },
    { "schema_name": "public", "name": "order_items", "reason": "matched" },
    { "schema_name": "public", "name": "products", "reason": "matched" }
  ],
  "provider": "mock",
  "model": "mock",
  "retrieval_ms": 2.1,
  "llm_ms": 0.1,
  "input_tokens": null,
  "output_tokens": null,
  "validation": { "is_valid": true, "...": "see /api/query/validate" },
  "explanation": ["Reads customers.", "..."],
  "failed_attempts": [],
  "history_id": 12
}
```

Always check `outcome` first:

| Outcome | `sql` | `message` |
|---|---|---|
| `sql` | The draft query | An assumption that was made, or `null` |
| `clarification` | `null` | A question to ask the user |
| `unsupported` | `null` | Why the database cannot answer it |

`sql` is what the LLM wrote and may be unsafe. Use `validation.safe_sql` instead. It is
`null` if the SQL was rejected. `validation` itself is `null` when there is no SQL.

`tables` lists what the LLM was shown and why each table was chosen. `retrieval_ms` and
`llm_ms` are separate, so slow answers can be traced to the right step.

### Corrections

If the SQL has a mistake that the LLM can fix, such as an unknown column, the LLM gets the
SQL and the problem back and tries again. `MAX_SQL_CORRECTIONS` sets the limit, 2 by default.
Every new draft is validated from the start.

- `failed_attempts` lists the earlier drafts as `{ "sql": "...", "problems": ["..."] }`.
- `llm_ms` and the token counts are totals over all attempts.
- There is no second try if the SQL would change data or has several statements, or if the
  LLM repeats the same SQL.
- If the last draft is still wrong, `validation.is_valid` is `false`.

`history_id` identifies the question in the history. Send it to `/execute`.

## POST /api/query/validate

Checks SQL of up to 10,000 characters:

```json
{ "sql": "SELECT product_name, price FROM products ORDER BY price DESC" }
```

```json
{
  "is_valid": true,
  "issues": [],
  "safe_sql": "SELECT\n  product_name,\n  price\nFROM public.products\nORDER BY\n  price DESC\nLIMIT 500",
  "tables": ["public.products"],
  "row_limit": 500,
  "row_limit_enforced": true,
  "validation_ms": 4.2,
  "explanation": [
    "Reads products.",
    "Returns product name and price.",
    "Sorts by price in descending order.",
    "Returns at most 500 rows, which is this application's own limit."
  ]
}
```

Rejected SQL also returns **200**, because the check itself worked. Then `is_valid` is
`false`, `safe_sql` is `null` and `issues` lists the reasons:

| Issue code | Meaning |
|---|---|
| `not_read_only` | Not a SELECT, or it writes or locks data |
| `multiple_statements` | More than one statement |
| `unknown_table`, `ambiguous_table` | A table is missing, hidden or needs its schema name |
| `unknown_column` | A column is missing, or exists in several tables |
| `forbidden_function`, `forbidden_type` | Not on the list of allowed functions or types |
| `unsupported_syntax` | Valid SQL that the validator does not allow |
| `unsupported_limit` | LIMIT is not a plain number |
| `too_complex` | Too long or too deeply nested |
| `syntax_error`, `empty` | Not usable SQL |
| `rejected_by_database` | PostgreSQL's planner found a mistake, such as comparing text with a number |

## POST /api/query/execute

Takes the same request as `/validate`, with an optional `history_id` from `/generate` that
saves the run with its question. The SQL is always validated again first.

```json
{ "sql": "SELECT status, COUNT(*) AS orders FROM orders GROUP BY status ORDER BY orders DESC LIMIT 2" }
```

```json
{
  "columns": [
    { "name": "status", "kind": "text" },
    { "name": "orders", "kind": "number" }
  ],
  "rows": [["delivered", 1078], ["cancelled", 112]],
  "row_count": 2,
  "may_have_more_rows": false,
  "execution_ms": 7.4,
  "sql": "SELECT\n  status,\n  COUNT(*) AS orders\nFROM public.orders\n...",
  "explanation": ["Reads orders.", "Makes one group for each status.", "..."],
  "validation_ms": 2.0,
  "history_id": 13
}
```

- `rows` holds lists, not objects, because two columns may have the same name.
- `kind` is `number`, `date`, `boolean` or `text`.
- `sql` is the text that ran. It can differ from the request.
- `may_have_more_rows` is `true` when the application's own row limit was reached.
- An empty result is a success, with `rows` empty and `columns` still filled in.

How values are sent:

| Value | Sent as |
|---|---|
| Whole numbers up to 9,007,199,254,740,991 | Numbers |
| Larger numbers, `NaN` and `Infinity` | Text, because JavaScript cannot hold them exactly |
| Decimals | Numbers, rounded to about 16 digits |
| Dates, times and intervals | PostgreSQL's own text, such as `2025-01-31` or `1 year 2 mons` |
| Arrays | Lists |

## Query history

`GET /api/query/history?limit=20` returns up to 100 entries, newest first:

```json
{
  "entries": [
    {
      "id": 12,
      "question": "How many orders have each status?",
      "generated_sql": "SELECT status, COUNT(*) FROM orders GROUP BY status",
      "submitted_sql": "SELECT\n  status,\n  COUNT(*)\nFROM public.orders\n...",
      "status": "succeeded",
      "error_code": null,
      "execution_ms": 7.4,
      "row_count": 4,
      "created_at": "2026-12-27T17:33:01.218710Z"
    }
  ],
  "next_before_id": null
}
```

For the next, older page, send `next_before_id` as `before_id`. It is `null` on the last page.

| `status` | Meaning |
|---|---|
| `not_run` | The SQL is valid, but nobody has run it |
| `succeeded` | It ran |
| `failed` | PostgreSQL could not run it |
| `rejected` | Validation refused it |
| `unanswered` | The LLM asked a question back, or could not answer |

- The first run of a question completes its entry. Every later run adds a new entry.
- `POST /api/query/history/{id}/run` validates the saved SQL again, because the rules or
  the tables may have changed. The response is the same as for `/execute`.
- Rows are never stored, so running a query again can give a different result.
- Questions are not saved if the LLM or the target database is unavailable.
- If the history database is unavailable, queries still work but take about 2 seconds
  longer, and `history_id` is `null`.

## Errors

Every error has a `detail` field. Application errors add a stable `code` that clients
can check. Internal details are logged on the server and never returned.

```json
{ "detail": "Could not connect to the database. ...", "code": "database_unavailable" }
```

| Status | Code | Meaning |
|---|---|---|
| 503 | `database_unavailable` | The database cannot be reached or refused the login |
| 500 | `database_error` | The database reported an unexpected error |
| 503 | `database_busy` | All database connections are in use |
| 422 | `query_rejected` | The SQL failed validation and was not run |
| 422 | `query_failed` | PostgreSQL could not run the SQL |
| 422 | `query_too_expensive` | The query needed too much memory or disk space |
| 422 | `result_too_large` | The result was larger than the size limit |
| 504 | `query_timeout` | The query ran longer than the time limit |
| 404 | `history_not_found` | There is no history entry with this id |
| 422 | `nothing_to_run` | The history entry has no SQL |
| 503 | `history_unavailable` | The history database cannot be reached |
| 503 | `llm_not_configured` | The API key or model name is missing or rejected |
| 503 | `llm_rate_limited` | The provider's rate or spending limit was reached |
| 503 | `llm_unavailable` | The provider is unreachable or overloaded |
| 502 | `llm_invalid_response` | The LLM's reply was cut off or malformed |
| 422 | `llm_refused` | The LLM declined to answer |
| 403 | `cross_site_request` | Another website tried to send a command through the user's browser |

Invalid input also returns 422, with FastAPI's own `detail` list and no `code`. A request for a
host name that is not in `ALLOWED_HOSTS` gets a plain-text 400.
