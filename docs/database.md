# Database

## What runs where

Docker Compose starts one PostgreSQL 17 container on `127.0.0.1:5434`. It is only
reachable from this computer. It holds three databases:

| Database | Purpose |
|---|---|
| `company_db` | Sample data that users ask questions about (the *target* database) |
| `company_test_db` | Scratch space for integration tests, which create and drop tables |
| `nl2sql_app` | The application's own data: the query history (the *application* database) |

## Roles

| Role | Used by | Can do |
|---|---|---|
| `nl2sql_admin` | Docker, once, during setup | Everything. The app never uses it. |
| `nl2sql_reader` | The application | `SELECT` on `company_db`; no writes, no new tables. Tests also use it in `company_test_db`. |
| `nl2sql_app` | The application, for history only | Owns `nl2sql_app`; cannot open `company_db` |
| `nl2sql_test` | Integration tests | Owns `company_test_db`; cannot open the other two |

`nl2sql_reader` is protected twice. Its sessions start in read-only mode, and it has
no write privileges. The first can be switched off by a session, so the second is the
one that matters. The integration tests check both.

## Resource limits

| Limit | Value | Set by |
|---|---|---|
| Query time | 10 s (`QUERY_TIMEOUT_SECONDS`) | The application, for each connection |
| Query time, backstop | 30 s | The role |
| Waiting for a lock | 2 s | Both |
| Idle inside a transaction | 60 s | The role |
| Temporary disk space per process | 256 MB | The role; only an administrator can change it |
| Rows returned | 500 (`MAX_RESULT_ROWS`) | The validator, as a `LIMIT` |
| Size of a result | 5 MB as text (`MAX_RESULT_BYTES`) | The executor, measured inside PostgreSQL |

The role's limits are in `database/init/04_limits.sql`. The same file takes away functions that
PostgreSQL gives to every role and that queries never need: storing large objects, holding
advisory locks and stopping sessions. If your container was created before Phase 8, apply it
without losing data:

```powershell
docker compose exec postgres psql -U nl2sql_admin -d company_db -f /docker-entrypoint-initdb.d/04_limits.sql
```

## Query history

The application creates the table `query_history` in `nl2sql_app` when it is first needed.

| Column | Content |
|---|---|
| `id` | Number of the entry; newer entries have higher numbers |
| `question` | The question, or null if SQL was run without one |
| `generated_sql` | What the LLM wrote |
| `submitted_sql` | What was sent to be run. The dashboard saves edited SQL as an entry of its own |
| `status` | `not_run`, `succeeded`, `failed`, `rejected` or `unanswered` |
| `error_code` | Why it failed, as one of the [API's codes](api.md#errors) |
| `execution_ms`, `row_count` | Filled in after a successful run |
| `created_at` | When the entry was made |

Result rows are never stored. Entries are kept until you delete them.

If your container was created before Phase 6, add `APP_DB_PASSWORD` to `.env` and create the
database. No data is lost:

```powershell
docker compose up -d --wait postgres
```
```powershell
docker compose exec postgres psql -U nl2sql_admin -d company_db -f /docker-entrypoint-initdb.d/05_app_database.sql
```

## Sample schema

```mermaid
erDiagram
    departments ||--o{ employees : employs
    employees |o--o{ employees : manages
    employees |o--o{ orders : "sells (empty if online)"
    customers ||--o{ orders : places
    categories ||--o{ products : groups
    orders ||--|{ order_items : contains
    products ||--o{ order_items : "sold as"

    departments { int department_id PK }
    employees { int employee_id PK
                int department_id FK
                int manager_id FK
                numeric salary }
    customers { int customer_id PK }
    categories { int category_id PK }
    products { int product_id PK
               int category_id FK
               numeric price }
    orders { int order_id PK
             int customer_id FK
             int employee_id FK
             date order_date
             order_status status }
    order_items { int order_id PK, FK
                  int product_id PK, FK
                  int quantity
                  numeric unit_price }
```

Some choices make questions realistically hard:

- **Orders have no total column.** Revenue is `SUM(quantity * unit_price)`, which needs joins.
- **`unit_price` differs from `products.price`.** It records the price at the time of sale.
- **Some orders are cancelled.** Whether they count as revenue is a real ambiguity.
- **Some rows have no match.** One department has no employees, some customers have
  never ordered and two products have never sold.

All people and email addresses are fictional.

## Resetting the data

Dates are relative to the day the volume was created, so "last 30 days" questions
return less as the data ages. The scripts in `database/init` run only when the volume
is empty. To apply changes to them, change passwords, or refresh the dates, recreate
the volume. **This permanently deletes everything in this project's databases, including
the query history:**

```powershell
docker compose down --volumes
```
```powershell
docker compose up -d --wait
```

If you run only the database in Docker, add `postgres` to the last command.

**The container's clock is in UTC.** `CURRENT_DATE` can therefore be a day behind yours. In India,
"today" in a question means yesterday until 5:30 in the morning.

## Schema inspection

The inspector reads structure from PostgreSQL's catalogs and never reads rows.

- **Only readable tables are reported.** PostgreSQL's catalogs list every table, even
  those a role cannot query. The inspector checks `has_table_privilege`, so the LLM
  never hears about tables the application may not read.
- **Only configured schemas are read** (`TARGET_DB_SCHEMAS`). System schemas are
  rejected at startup.
- **Results are cached for 5 minutes** (`SCHEMA_CACHE_TTL_SECONDS`). After changing a
  table, call `GET /api/database/schema?refresh=true` to see it immediately.

Current limits: views are not reported, and a table where the role can read only some
columns is hidden completely.
