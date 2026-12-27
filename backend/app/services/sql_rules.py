"""What generated SQL may contain. Anything that is not listed here is rejected.

These are allowlists on purpose. With a blocklist, every dangerous feature that was
forgotten, or that a new PostgreSQL or SQLGlot version adds, would be let through.
"""

from sqlglot import exp

ALLOWED_STATEMENTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)

# Matched by exact type, so a subclass is not allowed just because its parent is.
ALLOWED_NODES = frozenset(
    {
        # Structure of a query
        *ALLOWED_STATEMENTS,
        exp.CTE, exp.Cube, exp.Distinct, exp.Filter, exp.From, exp.Group, exp.GroupingSets,
        exp.Having, exp.Join, exp.Lateral, exp.Limit, exp.Offset, exp.Order, exp.Ordered,
        exp.Rollup, exp.Subquery, exp.Table, exp.TableAlias, exp.Values, exp.Where,
        exp.Window, exp.WindowSpec, exp.With, exp.WithinGroup,
        # Names and values
        exp.Alias, exp.Array, exp.Boolean, exp.Column, exp.DataType, exp.DataTypeParam,
        exp.Identifier, exp.Interval, exp.Kwarg, exp.Literal, exp.Null, exp.Paren, exp.Star, exp.Tuple,
        exp.Var,
        # Operators
        exp.Add, exp.All, exp.And, exp.Any, exp.AtTimeZone, exp.Between, exp.Case, exp.Cast,
        exp.Div, exp.DPipe, exp.EQ, exp.Escape, exp.Exists, exp.GT, exp.GTE, exp.If,
        exp.ILike, exp.In, exp.Is, exp.Like, exp.LT, exp.LTE, exp.Mod, exp.Mul, exp.Neg,
        exp.NEQ, exp.Not, exp.NullSafeEQ, exp.NullSafeNEQ, exp.Or, exp.RegexpILike,
        exp.RegexpLike, exp.Sub,
        # Functions written without a normal name(...) call
        exp.CurrentDate, exp.CurrentTimestamp, exp.Unnest,
    }
)  # fmt: skip

# Named so that the message can say "read-only" instead of "unsupported".
WRITE_NODES = (
    exp.Alter, exp.Copy, exp.Create, exp.Delete, exp.Drop, exp.Grant, exp.Insert, exp.Into,
    exp.Lock, exp.Merge, exp.Revoke, exp.TruncateTable, exp.Update,
)  # fmt: skip

# PostgreSQL function names. Left out deliberately: functions that sleep, read files or
# settings, run SQL held in text (query_to_xml), change sequences, or build huge strings
# from tiny input (repeat, lpad, format).
ALLOWED_FUNCTIONS = frozenset(
    """
    count sum avg min max string_agg array_agg bool_and bool_or every grouping
    stddev stddev_pop stddev_samp variance var_pop var_samp corr
    percentile_cont percentile_disc mode
    row_number rank dense_rank percent_rank cume_dist ntile
    lag lead first_value last_value nth_value
    abs ceil ceiling floor round trunc mod div power sqrt exp ln log sign
    greatest least width_bucket
    lower upper initcap length char_length character_length trim btrim ltrim rtrim
    left right substring substr position strpos replace concat concat_ws split_part
    starts_with reverse regexp_replace
    extract date_part date_trunc age to_char to_date to_timestamp make_date make_interval
    coalesce nullif generate_series all
    """.split()
)

# Types such as regclass are absent because casting to them looks up system objects.
ALLOWED_CAST_TYPES = frozenset(
    {
        exp.DType.ARRAY, exp.DType.BIGINT, exp.DType.BOOLEAN, exp.DType.CHAR, exp.DType.DATE,
        exp.DType.DECIMAL, exp.DType.DOUBLE, exp.DType.FLOAT, exp.DType.INT,
        exp.DType.INTERVAL, exp.DType.SMALLINT, exp.DType.TEXT, exp.DType.TIME,
        exp.DType.TIMESTAMP, exp.DType.TIMESTAMPTZ, exp.DType.UUID, exp.DType.VARCHAR,
    }
)  # fmt: skip
