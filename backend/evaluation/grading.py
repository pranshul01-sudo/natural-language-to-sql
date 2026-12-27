"""Decides whether two query results say the same thing.

Forgiving about form: column names, column order, extra columns, rounding to two decimals
and the way a month is written. Strict about content: every expected value must be there, in
the right row, with no rows missing, added or repeated.
"""

import re
from datetime import datetime
from typing import Any

Rows = list[list[Any]]

# Accepts a value rounded to two decimals, which is how people write money.
TOLERANCE = 0.005 + 1e-9

_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_MIDNIGHT = re.compile(r"(\d{4}-\d{2}-\d{2}) 00:00:00([+-]\d{2}(:?\d{2})?)?")
_YEAR_MONTH = re.compile(r"\d{4}-\d{2}")
_MONTH_NAMES = ("%B %Y", "%b %Y")


def same_result(expected: Rows, actual: Rows, ordered: bool = False) -> bool:
    """True if some choice of the actual columns gives exactly the expected rows."""
    if len(expected) != len(actual):
        return False
    if not expected:
        return True
    want = [[_normalise(value) for value in row] for row in expected]
    have = [[_normalise(value) for value in row] for row in actual]

    # For each expected column, the actual columns that hold the same values. This leaves
    # few combinations to try, even when a query returns many columns.
    candidates = [
        [
            j
            for j in range(len(have[0]))
            if _same_rows([[row[i]] for row in want], [[row[j]] for row in have], ordered)
        ]
        for i in range(len(want[0]))
    ]

    def choose(chosen: list[int]) -> bool:
        if len(chosen) == len(candidates):
            return _same_rows(want, [[row[j] for j in chosen] for row in have], ordered)
        return any(
            choose([*chosen, j]) for j in candidates[len(chosen)] if j not in chosen
        )

    return choose([])


def _same_rows(want: Rows, have: Rows, ordered: bool) -> bool:
    if ordered:
        return all(map(_same_row, want, have))
    unused = list(have)
    for row in want:
        match = next((i for i, other in enumerate(unused) if _same_row(row, other)), None)
        if match is None:
            return False
        unused.pop(match)
    return True


def _same_row(want: list[Any], have: list[Any]) -> bool:
    return all(map(_same_value, want, have))


def _same_value(want: Any, have: Any) -> bool:
    if isinstance(want, float) and isinstance(have, float):
        return abs(want - have) <= TOLERANCE
    return type(want) is type(have) and want == have


def _normalise(value: Any) -> Any:
    """Give values that mean the same the same form."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if _NUMBER.fullmatch(text):
        return float(text)
    if match := _MIDNIGHT.fullmatch(text):
        return match.group(1)
    if _YEAR_MONTH.fullmatch(text):
        return f"{text}-01"
    for pattern in _MONTH_NAMES:
        try:
            return datetime.strptime(" ".join(text.split()), pattern).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return text
