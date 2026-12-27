"""Chooses which tables the LLM needs to see for a question.

Four steps, all deterministic:
1. Score each table by how well its names, comments and enum values match the question.
2. Add a table with a date column if the question is about time and none was chosen.
3. Add the tables needed to join the chosen ones, by following foreign keys.
4. If a word matched nothing, add the tables linked to the chosen ones, also through a
   junction table. The word may be stored data ("laptop") or an unknown synonym.

The rules lean towards including too much. An extra table costs a few tokens, but a
missing one makes the question impossible to answer.
"""

from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from app.database.models import DatabaseSchema, TableInfo
from app.services.vocabulary import STOPWORDS, SYNONYMS, TIME_WORDS, words

TableKey = tuple[str, str]
Reason = Literal[
    "matched", "date column", "join path", "linked, unclear word", "no match, small schema"
]

TABLE_NAME_WEIGHT = 4.0
COLUMN_NAME_WEIGHT = 2.0
ENUM_VALUE_WEIGHT = 2.0
COMMENT_WEIGHT = 0.5
SYNONYM_FACTOR = 0.7
# A table must score at least this share of the best table's score.
RELATIVE_THRESHOLD = 0.25
# A word the user typed is specific if it points to at most this many tables.
SPECIFIC_WORD_MAX_TABLES = 2


@dataclass(frozen=True)
class SelectedTable:
    table: TableInfo
    reason: Reason


@dataclass(frozen=True)
class _Matches:
    scores: dict[TableKey, float]
    # Tables that a specific word points to. This matters when one table dominates: in
    # "cancelled orders per sales representative", orders scores so high that employees
    # would miss the threshold, though "representative" clearly points to it.
    specific: set[TableKey]
    every_word_matched: bool


def select_tables(schema: DatabaseSchema, question: str, max_tables: int) -> list[SelectedTable]:
    """Return the relevant tables, best match first. Empty means nothing matched."""
    tables = {(table.schema_name, table.name): table for table in schema.tables}
    matches = _match_question(tables, question)
    scores = matches.scores

    if not scores:
        # A small schema is cheap to send whole, and the LLM may see a link that
        # keywords missed. A large one is not, so the caller asks the user instead.
        if len(tables) <= max_tables:
            return [SelectedTable(table, "no match, small schema") for table in tables.values()]
        return []

    threshold = max(scores.values()) * RELATIVE_THRESHOLD
    ranked = sorted(scores, key=lambda key: (-scores[key], key))
    reasons: dict[TableKey, Reason] = {
        key: "matched"
        for key in ranked[:max_tables]
        if scores[key] >= threshold or key in matches.specific
    }

    neighbours = _foreign_key_graph(tables)
    mentions_time = not TIME_WORDS.isdisjoint(words(question))
    if mentions_time and not any(_has_date(tables[key]) for key in reasons):
        dated = {key for key, table in tables.items() if _has_date(table)}
        for key in _shortest_path(neighbours, reasons, dated)[-1:]:
            reasons[key] = "date column"

    _add_join_paths(reasons, neighbours)
    if not matches.every_word_matched:
        linked = sorted({other for chosen in reasons for other in neighbours[chosen]})
        # A junction table such as order_items says little without both tables it joins.
        beyond = sorted({side for key in linked for side in _sides_of_junction(tables[key])})
        for key in [*linked, *beyond]:
            if key in tables and len(reasons) < max_tables:
                reasons.setdefault(key, "linked, unclear word")
    return [SelectedTable(tables[key], reason) for key, reason in reasons.items()]


def _match_question(tables: dict[TableKey, TableInfo], question: str) -> _Matches:
    # Numbers are values to filter by. They never name a table.
    asked = {word for word in words(question) if not word.isdigit()} - STOPWORDS - TIME_WORDS
    # Each term keeps its highest strength: a word used directly beats a synonym.
    terms = {
        synonym: SYNONYM_FACTOR for word in asked for synonym in SYNONYMS.get(word, ())
    } | dict.fromkeys(asked, 1.0)

    scores: dict[TableKey, float] = defaultdict(float)
    specific: set[TableKey] = set()
    matched_terms: set[str] = set()
    for term, strength in terms.items():
        for weight, matches in _find_term(tables, term):
            if not matches:
                continue
            # Only the closest names count, so "orders" beats "order_items" for
            # "order". Sharing the weight makes common words like "name" count less.
            best = max(matches.values())
            winners = [key for key, coverage in matches.items() if coverage == best]
            for key in winners:
                scores[key] += weight * strength * best / len(winners)
            # Kinds of match come strongest first, so only the first one decides.
            if (
                term in asked
                and term not in matched_terms
                and len(winners) <= SPECIFIC_WORD_MAX_TABLES
            ):
                specific.update(winners)
            matched_terms.add(term)

    return _Matches(
        scores=dict(scores),
        specific=specific,
        every_word_matched=all(
            word in matched_terms or not matched_terms.isdisjoint(SYNONYMS.get(word, ()))
            for word in asked
        ),
    )


def _find_term(
    tables: dict[TableKey, TableInfo], term: str
) -> Iterable[tuple[float, dict[TableKey, float]]]:
    """Yield (weight, {table: how much of the name the term covers}), strongest kind first."""
    table_names: dict[TableKey, float] = {}
    column_names: dict[TableKey, float] = {}
    enum_values: dict[TableKey, float] = {}
    comments: dict[TableKey, float] = {}

    for key, table in tables.items():
        if coverage := _coverage(term, table.name):
            table_names[key] = coverage

        references = {
            column: (fk.referred_schema, fk.referred_table)
            for fk in table.foreign_keys
            for column in fk.columns
        }
        for column in table.columns:
            # A key such as orders.customer_id says little about orders itself, and
            # the table it points to is already matched by name.
            is_key = column.is_primary_key or column.name in references
            if not is_key and (coverage := _coverage(term, column.name)):
                column_names[key] = max(coverage, column_names.get(key, 0))
            if any(term in words(value) for value in column.enum_values or ()):
                enum_values[key] = 1.0
            if column.comment and term in words(column.comment):
                comments[key] = 1.0
                # "Sales representative" on orders.employee_id also describes employees.
                if column.name in references:
                    comments[references[column.name]] = 1.0

    yield TABLE_NAME_WEIGHT, table_names
    yield COLUMN_NAME_WEIGHT, column_names
    yield ENUM_VALUE_WEIGHT, enum_values
    yield COMMENT_WEIGHT, comments


def _coverage(term: str, identifier: str) -> float:
    parts = words(identifier)
    return 1 / len(parts) if term in parts else 0.0


def _has_date(table: TableInfo) -> bool:
    return any(column.data_type.startswith(("DATE", "TIMESTAMP")) for column in table.columns)


def _foreign_key_graph(tables: dict[TableKey, TableInfo]) -> dict[TableKey, set[TableKey]]:
    """Joins work in both directions, so the graph is undirected."""
    neighbours: dict[TableKey, set[TableKey]] = {key: set() for key in tables}
    for key, table in tables.items():
        for foreign_key in table.foreign_keys:
            referred = (foreign_key.referred_schema, foreign_key.referred_table)
            if referred != key and referred in neighbours:
                neighbours[key].add(referred)
                neighbours[referred].add(key)
    return neighbours


def _sides_of_junction(table: TableInfo) -> set[TableKey]:
    """The tables that a junction table joins. Empty for any other kind of table.

    A junction table records a many-to-many link, so its primary key is made of references.
    """
    referring = {column for fk in table.foreign_keys for column in fk.columns}
    key_is_references = bool(table.primary_key) and set(table.primary_key) <= referring
    if len(table.foreign_keys) < 2 or not key_is_references:
        return set()
    return {(fk.referred_schema, fk.referred_table) for fk in table.foreign_keys}


def _shortest_path(
    neighbours: dict[TableKey, set[TableKey]],
    starts: Iterable[TableKey],
    targets: set[TableKey],
) -> list[TableKey]:
    """Breadth-first search from any start to the nearest target. Empty if unreachable."""
    came_from: dict[TableKey, TableKey | None] = {start: None for start in starts}
    queue = deque(came_from)
    while queue:
        current = queue.popleft()
        if current in targets:
            path = []
            step: TableKey | None = current
            while step is not None:
                path.append(step)
                step = came_from[step]
            return path[::-1]
        # Sorted so that equally short paths always give the same result.
        for neighbour in sorted(neighbours[current]):
            if neighbour not in came_from:
                came_from[neighbour] = current
                queue.append(neighbour)
    return []


def _add_join_paths(
    reasons: dict[TableKey, Reason], neighbours: dict[TableKey, set[TableKey]]
) -> None:
    """Grow one connected group from the best table until it reaches every chosen table."""
    remaining = list(reasons)
    connected = {remaining.pop(0)}
    while remaining:
        path = _shortest_path(neighbours, sorted(connected), set(remaining))
        if not path:
            break  # The rest have no foreign-key link. The LLM still sees them.
        for key in path:
            reasons.setdefault(key, "join path")
        connected.update(path)
        remaining = [key for key in remaining if key not in connected]
