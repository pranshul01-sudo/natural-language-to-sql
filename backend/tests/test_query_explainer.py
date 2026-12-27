"""Explanations must be right, and must not leave parts of a query out."""

import pytest
import sqlglot
from sqlglot import TokenType, exp

from app.services.query_explainer import explain
from app.services.sql_validator import SqlValidator, ValidationResult
from tests.sql_cases import ACCEPTED


@pytest.fixture
def explain_sql(company_schema):
    validator = SqlValidator(max_rows=500)

    def run(sql: str) -> list[str]:
        result = validator.validate(sql, company_schema)
        assert result.is_valid, result.issues
        return explain(result)

    return run


def test_example_from_the_brief(explain_sql):
    sql = "SELECT employee_name, salary FROM employees ORDER BY salary DESC LIMIT 5"

    assert explain_sql(sql) == [
        "Reads employees.",
        "Returns employee name and salary.",
        "Sorts by salary in descending order.",
        "Returns at most 5 rows.",
    ]


@pytest.mark.parametrize("sql", ACCEPTED)
def test_nothing_is_left_out(explain_sql, company_schema, sql):
    """Every table, column and text value in the query must appear in the explanation."""
    text = " ".join(explain_sql(sql)).replace("_", " ")
    tree = sqlglot.parse_one(sql, read="postgres")
    used = {node.name for node in tree.find_all(exp.Table, exp.Column) if node.name}
    # Read from the text, because the tree stores some values in SQLGlot's own notation.
    tokens = sqlglot.tokenize(sql, read="postgres")
    used |= {token.text for token in tokens if token.token_type == TokenType.STRING}
    used.discard("dow")  # PostgreSQL's short name is written out as "weekday number"

    missing = {name for name in used if name.replace("_", " ").lower() not in text.lower()}

    assert missing == set()


@pytest.mark.parametrize(
    ("sql", "sentence"),
    [
        (
            "SELECT customer_name FROM customers c LEFT JOIN orders o USING (customer_id)",
            "Adds matching rows from orders with the same customer id, and keeps rows that have"
            " no match.",
        ),
        (
            "SELECT customer_name FROM customers c WHERE NOT EXISTS"
            " (SELECT 1 FROM orders o WHERE o.customer_id = c.customer_id)",
            "Keeps only rows where there is no row in orders where customer id matches.",
        ),
        (
            "SELECT e.employee_name FROM employees e JOIN employees m ON m.employee_id = e.manager_id",
            'Adds matching rows from employees (called "m") where employee id of m is manager id'
            " of e, and drops rows that have no match.",
        ),
        ("SELECT price FROM products, orders", "Combines every row with every row of orders."),
        (
            "SELECT category_id, COUNT(DISTINCT price) AS n FROM products GROUP BY 1 HAVING COUNT(*) > 2",
            "Keeps only groups where the number of rows is greater than 2.",
        ),
        (
            "SELECT COUNT(DISTINCT customer_id) AS n FROM orders",
            "Returns n (the number of different customer id).",
        ),
        # The brackets show that the filter belongs to the count and not to the division.
        (
            "SELECT COUNT(*) FILTER (WHERE price > 5) / COUNT(*) AS n FROM products",
            "Returns n ((the number of rows, using only rows where price is greater than 5) ÷ the"
            " number of rows).",
        ),
        # No words for this, so the SQL is shown.
        ("SELECT GREATEST(price, 5) AS n FROM products", "Returns n (`GREATEST(price, 5)`)."),
    ],
)
def test_wording(explain_sql, sql, sentence):
    assert sentence in explain_sql(sql)


@pytest.mark.parametrize(
    ("sql", "mentioned"),
    [
        ("SELECT price FROM products", True),
        ("SELECT COUNT(*) FROM products", False),
        ("SELECT category_id, COUNT(*) FROM products GROUP BY 1", True),
        ("SELECT COUNT(*) OVER () FROM products", True),
        ("SELECT price, (SELECT COUNT(*) FROM orders) FROM products", True),
    ],
)
def test_added_row_limit_is_mentioned_when_it_matters(explain_sql, sql, mentioned):
    assert ("application's own limit" in explain_sql(sql)[-1]) == mentioned


def test_incomplete_functions_do_not_crash(explain_sql):
    """PostgreSQL refuses COUNT(), but the explainer sees it first."""
    assert "`COUNT()`" in " ".join(explain_sql("SELECT COUNT() FROM orders"))


def test_rejected_sql_has_no_explanation():
    assert explain(ValidationResult(is_valid=False)) == []
