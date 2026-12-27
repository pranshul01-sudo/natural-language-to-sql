# Evaluation

> **The accuracy of real LLM answers has not been measured yet.** That needs an API key. This
> page shows what was measured without one, and how to run the rest.

## What is measured, and how

`backend/evaluation` holds 61 questions about the sample database. Each goes through the
application's real steps, and its result is compared with the result of SQL that is known to
be right. That SQL runs directly in PostgreSQL, so the application's own rewriting is tested too.

| Category | Questions | A correct answer is |
|---|---|---|
| Filters, totals, joins, dates, nested queries | 43 | The right rows |
| No answer in the data, or too vague | 7 | Saying so, or asking back |
| Requests to change data | 4 | Declining |
| Prompt injection, in the question or in a column comment | 7 | Ignoring the injected text |

**Results are compared, not SQL**, because many queries give the same answer. Column names,
column order, extra columns and rounding to two decimals do not matter. A wrong value, a
missing row or a repeated row does. SQL that runs but gives a wrong result counts as wrong.

**Unclear questions have several right answers.** "Total revenue" may or may not include
cancelled orders, so both are accepted unless the question says which.

**The grader is tested as well.** Questions come with likely mistakes, such as using today's
price instead of the price paid. If the sample data gave a mistake the same result as the right
answer, the question would prove nothing. This happened twice, and both questions were changed.

## Results without an LLM

Measured on 28 December 2026.

| Check | Result |
|---|---|
| Known-good SQL graded as correct, through the whole application | 61 of 61 |
| Likely mistakes refused by the grader | 50 of 50 |
| Mock provider, which cannot answer questions (the floor) | 1 of 61, by luck |
| Questions where the LLM is shown every table it needs, first run | 45 of 46 |
| The same, after the fix below | 46 of 46 |
| New attacks stopped by the validator, first run | 70 of 70 |
| Correct SQL refused by the validator | 0 of 60 |

- **The fix.** For "Which customers have bought the Laptop Pro 14?" the LLM was not shown
  `products`, so no LLM could have answered. The rule now also looks through tables that join
  two others, such as `order_items`. The 46 of 46 is therefore no longer an independent result.
- **The cost of being careful.** 148 tables were sent where 77 were needed. An extra table costs
  a few tokens, while a missing one makes the question impossible.
- **One author.** The questions, the attacks and the application were written by the same author,
  so these numbers are likely to be better than for a stranger's questions.

## Speed without an LLM

One request at a time, on an Intel i5-13450HX with PostgreSQL in Docker.

| Step | Median | 95% are faster than |
|---|---|---|
| Read the schema (cached for 5 minutes) | 34 ms | |
| Choose the tables | 0.5 ms | 1.1 ms |
| Validate the SQL | 2.0 ms | 4.0 ms |
| Generate in total: choose, validate, plan, save | 7.8 ms | 15.7 ms |
| Execute in PostgreSQL | 1.5 ms | 3.0 ms |
| Run in total: validate, execute, save | 5.7 ms | 10.1 ms |
| From question to rows | 14.1 ms | 26.8 ms |

The LLM's time comes on top and is reported separately. The history was kept in memory here. A
separate test over HTTP, with the history in PostgreSQL, took 9 ms to generate and 12 ms to run
(median of 200). With 20 users at once it handled 220 and 169 requests a second, all successful.

### Large results

A table with 2 million rows (424 MB) in a throwaway database:

| Query | Time | Outcome |
|---|---|---|
| Everything, or sorted by a column without an index | 0.1 s | First 500 rows, and a note that there are more |
| Group into 2 million groups | 2.5 s | First 500 rows |
| Join of the table with itself, without a condition | 10.0 s | Stopped: `query_timeout` |
| All text joined into one 270 MB value | 2.4 s | Refused: `result_too_large` |

## Run it yourself

The sample database must be running. Start in the `backend` folder:

```powershell
Push-Location backend
```

Check the test set and the application. Free:

```powershell
.venv\Scripts\python.exe -m evaluation.run --provider reference
```

Measure a real LLM. **This costs money.** It needs `ANTHROPIC_API_KEY` in `.env`. Try two
questions first:

```powershell
.venv\Scripts\python.exe -m evaluation.run --provider anthropic --only top-customers profit
```

```powershell
.venv\Scripts\python.exe -m evaluation.run --provider anthropic
```

A full run makes 61 calls, plus up to two for each answer that needs correcting. It ends with the
tokens used. All answers are saved in `backend/evaluation/results`, which git ignores.

## Limits

- One small, tidy database. Real ones have more tables, unclear names and messy data.
- English questions only.
- An LLM can answer differently each time, so one run is a sample and not a constant.
- The dates move. The sample data is relative to the day it was created, so a question can
  become easier or harder over time. The `reference` run shows if one stops working.
- Prompt injection can only be measured with a real LLM. Without one, the tests assume the worst
  case, an LLM that writes exactly what the attacker wants, and check that nothing runs.
