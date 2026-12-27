# Security

The system is not claimed to be fully secure. This page shows what it defends against, how that was
tested, and what remains open.

## Threat model

Protected: the database's contents and structure, tables the application hides, the
server's files and settings, and the server's availability.

Assumed hostile: the question, names and comments in the schema, and all SQL, whether an
LLM or a person wrote it.

Trusted: the `.env` file, the PostgreSQL administrator and the computer itself.

## How SQL is checked

| Step | Stops |
|---|---|
| 1. Parse, and require exactly one SELECT | `DROP`, `COPY`, `SET`, hidden second statements |
| 2. Every node, function and type must be allowed | Writes inside a CTE, row locks, `pg_sleep`, `pg_read_file`, `regclass` |
| 3. Every table must be in the inspected schema | System catalogs, hidden tables, other databases |
| 4. Unknown columns are reported | Invented columns, before PostgreSQL sees them |
| 5. An outer `LIMIT` of at most 500 is enforced | Huge results |
| 6. New SQL is written from the tree and checked again | Tricks with comments and formatting |

PostgreSQL adds its own layer: a role without write privileges, read-only sessions and
[resource limits](database.md#resource-limits). These hold even if the validator is wrong.

## How SQL is run

- Only the validator's rewritten SQL is run, never the text from the LLM or the request.
- PostgreSQL measures the result and sends nothing if it is over the size limit.
- Error messages about data are replaced, because PostgreSQL can quote stored values in
  them. Only the error's code is logged.
- Results are returned to the caller and not stored or logged.
- SQL from the history is validated again before it runs, like any other SQL.

## Does rewriting change the answer?

A wrong answer without an error is worse than a rejection, so this was measured. 329
expressions and queries were run as written and as rewritten: 321 gave the same result, 5
were rejected and 1 was not valid SQL. The other 2 use `%Y` or `%m` in `TO_CHAR`, which are
Python's date codes. PostgreSQL prints nonsense for them, and SQLGlot corrects them.

This found one real bug: SQLGlot applies `TIMESTAMP '2025-03-09 14:05'::date` in the wrong
order. That form is now rejected with advice to use `CAST`. 98 of the expressions are
in the test suite, so an SQLGlot upgrade that changes an answer will fail the tests.

## How the validator was tested

- **Fixed attacks.** Over 80 hostile or unusable statements, and 7 kinds of forbidden item
  placed in each of 27 positions in a query.
- **Random attacks judged by PostgreSQL.** `backend/tests/fuzz_validator.py` builds random
  queries. For each accepted one, PostgreSQL's planner lists the tables it would read, and
  any the validator did not report is a bypass.
- **False alarms.** 30 ordinary queries written once the rules were settled: 28 were accepted
  on the first run. The two rejections (`FETCH FIRST` and `REGEXP_REPLACE`) were then
  allowed.

- **New attacks, written last.** 70 statements that were not used to develop the validator. All
  were stopped on the first run.

### Two holes found this way, now fixed

1. **A look-alike letter exposed a system view.** Python lowercases the Kelvin sign
   (U+212A) to a plain `k`, but PostgreSQL does not. A CTE named `pg_locks` with that
   letter made the real `pg_locks` look like the CTE. The role is allowed to read that
   view, so PostgreSQL's permissions did not stop it.
2. **A 293-character query kept the server busy for 12 seconds.** Each alias doubled the
   one before it while columns were checked. The size of the expanded query is now capped.

No bypass has been found since. That is evidence, not proof.

## If the validator were bypassed

The 70 attacks were also run directly in a throwaway database as the application's role, as if
there were no validator. This shows what PostgreSQL's own layer is worth:

- **No attack changed or deleted a row, or reached a file or another program.** This also held
  after the session had switched read-only mode off.
- **Two could store data as "large objects".** That permission has been removed, together with
  advisory locks and stopping sessions.
- **The role can still change its own password and limits** once read-only mode is off.
  PostgreSQL has no way to forbid this. It would lock the application out until an administrator
  sets the password again.
- **The role can read PostgreSQL's catalogs**, such as role names and settings. Only the validator
  prevents this.

## Requests from other websites

The server listens only on this computer, but a website can still try to reach it through the
browser of someone who runs it.

| Attack | Defence |
|---|---|
| A website points its own name at `127.0.0.1` and reads the answers (DNS rebinding) | Only the names in `ALLOWED_HOSTS` are answered |
| A website sends a command without seeing the answer | Requests that a browser marks as cross-site are refused, except `GET` |

The first one worked until Phase 8: a request with a foreign name returned names and salaries.

## What is sent to the LLM provider

With `LLM_PROVIDER=anthropic`, each question sends:

- the question exactly as typed
- names, types, keys, comments and enum values of the selected tables
- fixed instructions
- when SQL is corrected: the LLM's own earlier SQL, and why it was refused

Never sent: rows from the database, passwords, connection details, or tables the
application's database role cannot read.

Two things to know:

- **Column comments and enum values are sent.** Do not keep secrets in them.
- **Questions can contain personal data** if a user types it. The application does not
  filter this.

With `LLM_PROVIDER=mock`, nothing leaves the computer.

## Prompt injection

An attacker may put instructions in a question, or in a column comment if they can edit
the schema. The defences so far:

1. Untrusted text, including refused SQL, is encoded as JSON strings. It cannot close the
   tag around it and pose as instructions or as extra schema.
2. The instructions say that text inside the schema, question and failed attempts is data.
3. The reply must fit a fixed structure. Refused, cut-off or malformed replies are
   rejected before their text is used.

These make attacks harder, not impossible. **A language model can still be talked into
writing harmful SQL**, so generated SQL is always treated as untrusted. The validator
checks it without asking the LLM, and the database role has no write permission in any
case.

The tests assume the worst: an LLM that writes exactly what an attacker wants. Nothing runs. How
often a real LLM can be tricked is [not measured yet](evaluation.md).

## Query history

- It is stored in a separate database, which the role that runs generated SQL cannot open.
- Questions and SQL are stored as typed, so they can contain personal data. Rows are not.
- There are no user accounts, so everyone who can reach the API sees the whole history.
- Entries are never deleted automatically.

## Dashboard

- It has no secrets. The connection and the API key are configured on the server only.
- Results, SQL and names from the database are shown as text, never as HTML.
- With Docker, a Content Security Policy also tells the browser to run only the dashboard's own
  scripts. If hostile text did reach the page as HTML, its script would not run.
- In the CSV, text that a spreadsheet would run as a formula, such as `=1+1`, gets a leading
  apostrophe. Remove it if another program reads the file and needs the exact text.

## Containers

| Measure | Effect |
|---|---|
| Only the web server has a port for the dashboard, and only on `127.0.0.1` | Other computers cannot reach the application |
| The web server is on a network without the database | Taking it over does not open a connection to PostgreSQL |
| The backend gets only its own settings | The administrator's password is not in its container |
| No root, no Linux capabilities, read-only files | A break-in could change neither code nor packages |
| Only listed files can enter an image | `.env` cannot be copied in by accident |

PostgreSQL's port is open on `127.0.0.1` as well, for development and tests. The backend can reach the
internet, because the LLM provider is there.

## Credentials

- Secrets live in `.env`, which git ignores, or in real environment variables.
- The API key is used only by the backend. It is never sent to the browser.
- Passwords and the key are held as `SecretStr`, which prints as `**********`.
- Errors from the database and the LLM provider are logged on the server. Users see a
  general message and a code.

## Known limits

- **Allowed queries can still be slow or use a lot of memory.** Each may use up to 10
  seconds, and PostgreSQL may build a value of up to 1 GB before the size check refuses it.
  Five at once fill the connection pool, and further requests get `database_busy`.
- **SQLGlot and PostgreSQL are different parsers** and may disagree in ways not yet found.
- **Every visible column can be read.** The application does not know that a column is
  sensitive. Remove the role's access to its table, or expose a separate schema.
- There is no login or rate limiting. Anyone who can reach the API can spend the API
  key's credit. Keep the server on `127.0.0.1`, and set a spending limit in the
  provider's console.
- Questions are limited to 500 characters and corrections to 2 (3 at most). This bounds the
  cost of one request but not the number of requests.
- **A question can take up to 6 minutes** in the worst case, if the LLM provider is very slow and
  the SQL needs correcting twice: three drafts, each tried at most twice with a limit of 60 seconds
  (`LLM_TIMEOUT_SECONDS`).
- With Docker, a request's body may have at most 256 kB. A backend started directly has no such
  limit: a 150 MB request was handled, but many at once could use up the memory.
- **It is built for one computer, not for the internet.** That would need HTTPS, a login, rate
  limits and a protected place for the secrets.
