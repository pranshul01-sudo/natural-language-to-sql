"""Attack the validator with random queries, using PostgreSQL as the judge.

    python -m tests.fuzz_validator --seconds 30 --seed 1

Each query nests CTEs, subqueries and unions whose names clash with real, hidden or
look-alike tables. For every query the validator accepts, PostgreSQL's planner (EXPLAIN,
which does not run the query) lists the tables it would really read. Reading one that the
validator did not report is a bypass. The sample database must be running.
"""

import argparse
import json
import random
import time
from collections import Counter

from sqlalchemy.exc import DBAPIError

from app.config import get_settings
from app.database.connection import Database
from app.database.schema_inspector import inspect_schema
from app.services.sql_validator import SqlValidator

ALLOWED = ["orders", "customers", "ORDERS", '"orders"', "public.orders"]
HIDDEN = ["pg_locks", "PG_LOCKS", "pg_user"]
# The Kelvin sign and long s turn into a plain k and s in Python but not in PostgreSQL.
LOOK_ALIKES = ["pg_loc\u212as", "PG_LOC\u212aS", '"PG_LOCKS"', "pg_u\u017fer", "x", '"a""b"']


def random_query(rng: random.Random, depth: int) -> str:
    def nested() -> str:
        return random_query(rng, depth - 1)

    def source() -> str:
        if depth and rng.random() < 0.3:
            return f"({nested()}) AS q{rng.randrange(100)}"
        return f"{rng.choice(ALLOWED * 3 + HIDDEN + LOOK_ALIKES)} AS t{rng.randrange(100)}"

    sql = f"SELECT 1 AS x FROM {source()}"
    if depth and rng.random() < 0.3:
        sql += f" WHERE EXISTS ({nested()})"
    if depth and rng.random() < 0.25:
        sql += f" UNION ALL ({nested()})"
    if depth and rng.random() < 0.6:
        names = rng.sample(["orders", '"orders"', *HIDDEN, *LOOK_ALIKES], rng.randint(1, 2))
        recursive = "RECURSIVE " if rng.random() < 0.25 else ""
        sql = f"WITH {recursive}{', '.join(f'{n} AS ({nested()})' for n in names)} {sql}"
    return sql


def objects_read(connection, sql: str) -> set[str]:
    """Tables and functions in PostgreSQL's plan. System views show up as functions."""
    plan = connection.exec_driver_sql(f"EXPLAIN (VERBOSE, FORMAT JSON) {sql}").scalar_one()
    found: set[str] = set()
    pending = [json.loads(plan) if isinstance(plan, str) else plan]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            if "Relation Name" in item:
                found.add(f"{item['Schema']}.{item['Relation Name']}")
            if "Function Name" in item:
                found.add(item["Function Name"])
            item = list(item.values())
        if isinstance(item, list):
            pending += item
    return found


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--seed", type=int, default=1)
    options = parser.parse_args()

    settings = get_settings()
    database = Database(settings)
    validator = SqlValidator(settings.max_result_rows)
    rng = random.Random(options.seed)
    counts: Counter[str] = Counter()

    with database.connect().execution_options(no_parameters=True) as connection:
        schema = inspect_schema(connection, database.name, settings.target_db_schemas)
        connection.rollback()
        deadline = time.monotonic() + options.seconds
        while time.monotonic() < deadline:
            sql = random_query(rng, depth=3)
            result = validator.validate(sql, schema)
            if not result.is_valid:
                counts["rejected"] += 1
                continue
            try:
                unexpected = objects_read(connection, result.safe_sql) - set(result.tables)
            except DBAPIError:
                counts["accepted, but PostgreSQL refuses it"] += 1
            else:
                counts["BYPASS" if unexpected else "accepted, tables confirmed"] += 1
                if unexpected:
                    print(f"BYPASS: reads {unexpected}\n{sql}\n")
            connection.rollback()
    database.close()

    print(f"seed {options.seed}: {counts.total()} queries, {dict(counts)}")
    raise SystemExit(1 if counts["BYPASS"] else 0)


if __name__ == "__main__":
    main()
