# Security

This page covers what exists so far. SQL validation, query limits and execution
controls are added in Phases 4 and 5. The system is not claimed to be fully secure.

## What is sent to the LLM provider

With `LLM_PROVIDER=anthropic`, each question sends:

- the question exactly as typed
- names, types, keys, comments and enum values of the selected tables
- fixed instructions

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

1. Untrusted text is encoded as JSON strings, so it cannot close the tag around it and
   pose as instructions or as extra schema.
2. The instructions say that text inside the schema and question is data.
3. The reply must fit a fixed structure. Refused, cut-off or malformed replies are
   rejected before their text is used.

These make attacks harder, not impossible. **A language model can still be talked into
writing harmful SQL**, so generated SQL is always treated as untrusted. In Phase 3
nothing executes it. From Phase 4 an independent validator checks it, and the database
role has no write permission in any case.

## Credentials

- Secrets live in `.env`, which git ignores, or in real environment variables.
- The API key is used only by the backend. It is never sent to the browser.
- Passwords and the key are held as `SecretStr`, which prints as `**********`.
- Errors from the database and the LLM provider are logged on the server. Users see a
  general message and a code.

## Known limits

- There is no login or rate limiting. Anyone who can reach the API can spend the API
  key's credit. Keep the server on `127.0.0.1`, and set a spending limit in the
  provider's console.
- Questions are limited to 500 characters, which bounds the cost of one request but not
  the number of requests.
