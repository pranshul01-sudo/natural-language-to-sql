"""Describes a query in plain English.

The text is built from the SQL itself, not by asking the LLM. An LLM would tend to repeat
what it meant to write, which hides exactly the mistakes an explanation should reveal.

Anything this module has no words for is shown as SQL in backticks, so it never guesses.
"""

import sqlglot
from sqlglot import exp

from app.services.sql_validator import ValidationResult

_COMPARISONS = {
    exp.EQ: "is", exp.NEQ: "is not", exp.GT: "is greater than", exp.GTE: "is at least",
    exp.LT: "is less than", exp.LTE: "is at most",
    exp.Like: "matches the pattern",
}  # fmt: skip
_ARITHMETIC = {exp.Add: "+", exp.Sub: "-", exp.Mul: "×", exp.Div: "÷", exp.DPipe: "joined with"}
_OF_ONE_VALUE = {
    exp.Sum: "the sum of", exp.Avg: "the average", exp.Min: "the lowest", exp.Max: "the highest",
    exp.Lower: "the lowercase", exp.Upper: "the uppercase", exp.Length: "the length of",
    exp.Abs: "the absolute value of", exp.ArrayAgg: "a list of", exp.Neg: "minus",
}  # fmt: skip
_WINDOW_ONLY = {
    exp.RowNumber: "the row number", exp.Rank: "the rank", exp.DenseRank: "the rank without gaps",
}  # fmt: skip
_DATE_PARTS = {
    "dow": "weekday number", "isodow": "weekday number", "doy": "day of the year",
    "epoch": "number of seconds",
}  # fmt: skip
_SET_OPERATIONS = {
    exp.Union: "Combines the rows of both queries",
    exp.Intersect: "Keeps only rows found in both queries",
    exp.Except: "Keeps rows of the first query that are not in the second",
}


def explain(query: ValidationResult) -> list[str]:
    """Explain SQL that passed validation, one sentence per step."""
    if not query.safe_sql:
        return []
    tree = sqlglot.parse_one(query.safe_sql, read="postgres")
    steps = _explain(tree)
    if query.row_limit_enforced and _returns_one_row(tree):
        steps.pop()  # The added limit changes nothing, so mentioning it would only confuse.
    elif query.row_limit_enforced:
        steps[-1] += ", which is this application's own limit"
    return [f"{step}." for step in steps]


def _returns_one_row(query: exp.Expr) -> bool:
    """True for totals over a whole table, such as SELECT COUNT(*) FROM orders."""
    if not isinstance(query, exp.Select) or query.args.get("group"):
        return False
    return any(
        total.parent_select is query and not total.find_ancestor(exp.Window)
        for item in query.expressions
        for total in item.find_all(exp.AggFunc)
    )


def _explain(query: exp.Expr) -> list[str]:
    if isinstance(query, exp.Subquery):
        return _explain(query.this) + _order_and_limit(query)

    steps = []
    if query.args.get("with_"):
        steps += [_prepare(cte.alias, cte.this) for cte in query.args["with_"].expressions]
    if isinstance(query, exp.SetOperation):
        first, second = _explain(query.left), _explain(query.right)
        duplicates = "removing duplicates" if query.args.get("distinct") else "keeping duplicates"
        steps += [
            f"First query: {_inline(first)}",
            f"Second query: {_inline(second)}",
            f"{_SET_OPERATIONS[type(query)]}, {duplicates}",
        ]
    else:
        steps += _explain_select(query)
    return steps + _order_and_limit(query)


def _explain_select(query: exp.Select) -> list[str]:
    steps = []
    sources = [query.args["from_"].this] if query.args.get("from_") else []
    joins = query.args.get("joins") or []
    for source in sources + [join.this for join in joins]:
        if isinstance(source, exp.Subquery) and isinstance(source.this, exp.Query):
            steps.append(_prepare(source.alias, source.this))

    steps += [f"Reads {_source(source)}" for source in sources]
    steps += [_join(join) for join in joins]
    if query.args.get("where"):
        steps.append(f"Keeps only rows where {_say(query.args['where'].this)}")
    if query.args.get("group"):
        steps.append(_group(query))
    if query.args.get("having"):
        steps.append(f"Keeps only groups where {_say(query.args['having'].this)}")

    steps.append(f"Returns {_list([_output(item) for item in query.expressions])}")
    distinct = query.args.get("distinct")
    if distinct and distinct.args.get("on"):
        on = distinct.args["on"]
        columns = on.expressions if isinstance(on, exp.Tuple) else [on]
        steps.append(f"Keeps only the first row for each {_list([_say(c) for c in columns])}")
    elif distinct:
        steps.append("Removes duplicate rows")
    if query.args.get("windows"):
        steps.append(f"Uses the window {_list([_sql(w) for w in query.args['windows']])}")
    return steps


def _prepare(name: str, query: exp.Expr) -> str:
    return f'Prepares a temporary result called "{name}": {_inline(_explain(query))}'


def _inline(steps: list[str]) -> str:
    return "; ".join(step[0].lower() + step[1:] for step in steps)


def _source(source: exp.Expr) -> str:
    if isinstance(source, exp.Table) and isinstance(source.this, exp.Identifier):
        used_twice = source.parent_select and _uses(source.parent_select, source.name) > 1
        return _words(source.name) + (f' (called "{source.alias}")' if used_twice else "")
    if isinstance(source, exp.Subquery) and source.alias:
        return f'"{source.alias}"'
    return _sql(source)


def _uses(select: exp.Expr, table: str) -> int:
    """How often a query reads the same table. More than once means a self-join."""
    tables = [t for t in select.find_all(exp.Table) if t.parent_select is select]
    return [t.name for t in tables].count(table)


def _join(join: exp.Join) -> str:
    if isinstance(join.this, exp.Lateral) and isinstance(join.this.this, exp.Subquery):
        text = f'For each row, adds "{join.this.alias}": {_inline(_explain(join.this.this.this))}'
        return f"{text}; rows with no result are {'kept' if join.side == 'LEFT' else 'dropped'}"

    source = _source(join.this)
    condition = join.args.get("on")
    if join.args.get("using"):
        match = f" with the same {_list([_words(c.name) for c in join.args['using']])}"
    elif condition is None or isinstance(condition, exp.Boolean):
        match = ""
    else:
        match = f" where {_say(condition)}"

    if join.args.get("method"):
        return f"Combines the rows using `{_sql(join).strip('`')}`"
    if join.side == "LEFT":
        return f"Adds matching rows from {source}{match}, and keeps rows that have no match"
    if join.side:
        return f"Combines with {source}{match}, using a {join.side.lower()} join"
    if not match:
        return f"Combines every row with every row of {source}"
    return f"Adds matching rows from {source}{match}, and drops rows that have no match"


def _group(query: exp.Select) -> str:
    group = query.args["group"]
    if any(group.args.get(key) for key in ("rollup", "cube", "grouping_sets")):
        return f"Groups rows using `{_sql(group).strip('`')}`"
    return f"Makes one group for each {_list([_ordinal(e, query) for e in group.expressions])}"


def _ordinal(item: exp.Expr, query: exp.Expr) -> str:
    """GROUP BY 1 and ORDER BY 1 mean the first returned column."""
    if isinstance(item, exp.Literal) and item.is_int:
        outputs = query.selects
        if 0 < int(item.name) <= len(outputs):
            item = outputs[int(item.name) - 1]
            return _words(item.alias) if item.alias else _say(item)
    return _say(item)


def _output(item: exp.Expr) -> str:
    if isinstance(item, exp.Star) or (isinstance(item, exp.Column) and item.is_star):
        return "all columns" if not item.args.get("table") else f"all columns of {item.table}"
    if not isinstance(item, exp.Alias):
        return _say(item)
    name, meaning = _words(item.alias), _say(item.this)
    return name if name == meaning else f"{name} ({meaning})"


def _order_and_limit(query: exp.Expr) -> list[str]:
    steps = []
    if query.args.get("order"):
        steps.append(f"Sorts by {_order(query.args['order'], query)}")
    if query.args.get("offset"):
        steps.append(f"Skips the first {_say(query.args['offset'].expression)} rows")
    limit = query.args.get("limit")
    if limit:
        count = _say(limit.expression)
        steps.append(f"Returns at most {count} {'row' if count == '1' else 'rows'}")
    return steps


def _order(order: exp.Order, query: exp.Expr | None = None) -> str:
    parts = []
    for item in order.expressions:
        name = _ordinal(item.this, query) if query else _say(item.this)
        part = f"{name} in {'descending' if item.args.get('desc') else 'ascending'} order"
        # SQLGlot writes NULLS FIRST or LAST only when it differs from the default.
        written = item.sql("postgres")
        if written.endswith(("NULLS FIRST", "NULLS LAST")):
            part += f" with empty values {written.rsplit(' ', 1)[1].lower()}"
        parts.append(part)
    return ", then ".join(parts)


def _say(node: exp.Expr) -> str:
    """Put one expression into words, or fall back to its SQL."""
    kind = type(node)
    if kind is exp.Column and not node.is_star:
        return _column(node)
    if kind is exp.Literal:
        return f"'{node.name}'" if node.is_string else node.name
    if kind is exp.Paren:
        return f"({_say(node.this)})"
    if kind is exp.CurrentDate:
        return "today"
    if kind is exp.CurrentTimestamp:
        return "now"
    if kind is exp.Interval and isinstance(node.this, exp.Literal):
        unit = node.args.get("unit")
        return f"{node.this.name} {unit.name.lower()}" if unit else node.this.name

    if kind is exp.And:
        return f"{_say(node.left)} and {_say(node.right)}"
    if kind is exp.Or:
        return f"{_say(node.left)} or {_say(node.right)}"
    if kind is exp.Not:
        return _negation(node.this)
    if kind is exp.Is and isinstance(node.expression, exp.Null):
        return f"{_say(node.this)} is empty"
    if kind is exp.EQ and _same_column(node.left, node.right):
        return f"{_words(node.left.name)} matches"
    if kind is exp.ILike:
        return f"{_say(node.left)} matches {_say(node.right)} (ignoring upper and lower case)"
    if kind in _COMPARISONS:
        return f"{_say(node.left)} {_COMPARISONS[kind]} {_say(node.right)}"
    if kind is exp.Between:
        return f"{_say(node.this)} is between {_say(node.args['low'])} and {_say(node.args['high'])}"
    if kind is exp.In:
        return f"{_say(node.this)} is {_choices(node)}"
    if kind is exp.Exists:
        return f"there is a row in {_subquery(node.this)}"
    if kind is exp.Subquery and isinstance(node.this, exp.Select):
        return f"({_subquery(node.this)})"

    if kind in _ARITHMETIC:
        return f"{_operand(node.left)} {_ARITHMETIC[kind]} {_operand(node.right)}"
    if kind is exp.Count:
        return _count(node)
    if kind is exp.Distinct and len(node.expressions) == 1:
        return f"the different values of {_say(node.expressions[0])}"
    if kind in _OF_ONE_VALUE and node.this and not isinstance(node.this, exp.Order):
        return f"{_OF_ONE_VALUE[kind]} {_say(node.this)}"
    if kind is exp.Filter:
        return f"{_say(node.this)}, using only rows where {_say(node.expression.this)}"
    if kind is exp.Window:
        return _window(node)
    if kind is exp.Extract:
        part = node.this.name.lower()
        return f"the {_DATE_PARTS.get(part, part)} of {_say(node.expression)}"
    if kind is exp.TimestampTrunc:
        return f"{_say(node.this)} rounded down to the {node.args['unit'].name.lower()}"
    if kind is exp.Round and isinstance(node.args.get("decimals"), exp.Literal):
        value = node.this
        # SQLGlot adds this cast because PostgreSQL can only round decimals.
        if isinstance(value, exp.Cast) and value.to.this == exp.DType.DECIMAL:
            value = value.this
        digits = node.args["decimals"].name
        return f"{_say(value)}, rounded to {digits} decimal place{'' if digits == '1' else 's'}"
    if kind is exp.Coalesce and len(node.expressions) == 1:
        return f"{_say(node.this)}, or {_say(node.expressions[0])} if that is empty"
    if kind is exp.Cast and isinstance(node.this, exp.Literal):
        return _say(node.this)
    if kind is exp.Cast:
        return f"{_say(node.this)} as {node.to.sql('postgres').lower()}"
    return _sql(node)


def _operand(node: exp.Expr) -> str:
    """Bracket long phrases, so that it is clear what a sum or division applies to."""
    text = _say(node)
    bracketed = text.startswith("(") or text.startswith("`")
    return f"({text})" if not bracketed and ("," in text or " where " in text) else text


def _column(column: exp.Column) -> str:
    """Name the table only when the same table is used twice, as in a self-join."""
    select = column.find_ancestor(exp.Select)
    if column.table and select:
        tables = [t for t in select.find_all(exp.Table) if t.parent_select is select]
        own = next((t.name for t in tables if t.alias_or_name == column.table), None)
        if own and _uses(select, own) > 1:
            return f"{_words(column.name)} of {column.table}"
    return _words(column.name)


def _same_column(left: exp.Expr, right: exp.Expr) -> bool:
    return (
        isinstance(left, exp.Column)
        and isinstance(right, exp.Column)
        and left.name == right.name
        and left.table != right.table
    )


def _negation(node: exp.Expr) -> str:
    if isinstance(node, exp.Is) and isinstance(node.expression, exp.Null):
        return f"{_say(node.this)} is not empty"
    if isinstance(node, exp.In):
        return f"{_say(node.this)} is not {_choices(node)}"
    if isinstance(node, exp.Exists):
        return f"there is no row in {_subquery(node.this)}"
    return f"it is not true that {_say(node)}"


def _choices(node: exp.In) -> str:
    query = node.args.get("query")
    if query:
        return f"in the result of ({_subquery(query.this)})"
    return f"one of {_list([_say(item) for item in node.expressions], 'or')}"


def _subquery(query: exp.Expr) -> str:
    """A short form for a query inside an expression."""
    if isinstance(query, exp.Subquery):
        query = query.this
    simple = isinstance(query, exp.Select) and query.args.get("from_") and not any(
        query.args.get(key) for key in ("joins", "group", "having", "with_", "order", "distinct")
    )
    if not simple:
        return _sql(query)
    text = _source(query.args["from_"].this)
    if not isinstance(query.parent, exp.Exists):
        text = f"{_list([_output(item) for item in query.expressions])} in {text}"
    where = query.args.get("where")
    return f"{text} where {_say(where.this)}" if where else text


def _count(node: exp.Count) -> str:
    if isinstance(node.this, exp.Star) or isinstance(node.this, exp.Literal):
        return "the number of rows"
    if isinstance(node.this, exp.Distinct):
        return f"the number of different {_list([_say(e) for e in node.this.expressions])}"
    return f"the number of rows with a {_say(node.this)}" if node.this else _sql(node)


def _window(node: exp.Window) -> str:
    # Named windows and custom frames are shown as SQL instead of being left out.
    if node.args.get("spec") or node.args.get("alias"):
        return _sql(node)
    function = node.this
    if type(function) in _WINDOW_ONLY:
        text = _WINDOW_ONLY[type(function)]
    elif isinstance(function, (exp.Lag, exp.Lead)) and not function.args.get("offset"):
        which = "previous" if isinstance(function, exp.Lag) else "next"
        text = f"the {which} {_say(function.this)}"
    else:
        text = _say(function)
    if node.args.get("partition_by"):
        text += f" within each {_list([_say(e) for e in node.args['partition_by']])}"
    if node.args.get("order"):
        text += f", by {_order(node.args['order'])}"
    return text


def _words(name: str) -> str:
    return name.replace("_", " ")


def _list(items: list[str], last: str = "and") -> str:
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} {last} {items[-1]}"


def _sql(node: exp.Expr) -> str:
    return f"`{node.sql('postgres')}`"
