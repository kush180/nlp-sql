"""Checks that keep generated SQL read-only."""

from __future__ import annotations

import re

import duckdb


class UnsafeQueryError(ValueError):
    """Raised when a query is not a single read-only SELECT statement."""


_ALLOWED_TYPES = {duckdb.StatementType.SELECT}

# Belt-and-braces keyword check on top of the parser. These never belong in a
# read-only analytical query, even inside a CTE. REPLACE is only blocked as a
# statement keyword (CREATE OR REPLACE, INSERT OR REPLACE, REPLACE INTO); when
# followed by "(" it is the harmless REPLACE() string function or DuckDB's
# SELECT * REPLACE (...) column modifier, so it is allowed.
_FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE(?!\s*\()|TRUNCATE|ATTACH|DETACH|"
    r"COPY|EXPORT|IMPORT|INSTALL|LOAD|PRAGMA|SET|RESET|CALL|CHECKPOINT|VACUUM|"
    r"GRANT|REVOKE|USE)\b",
    re.IGNORECASE,
)


def _strip_strings_and_comments(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    sql = re.sub(r"'(?:[^']|'')*'", "''", sql)
    sql = re.sub(r'"(?:[^"]|"")*"', '""', sql)
    return sql


def clean_sql(sql: str) -> str:
    """Remove markdown fences and trailing semicolons/whitespace."""
    sql = sql.strip()
    fence = re.search(r"```(?:sql)?\s*(.*?)```", sql, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        sql = fence.group(1).strip()
    return sql.rstrip("; \n\t")


def validate_select(sql: str) -> str:
    """Return the cleaned SQL if it is a single SELECT/WITH statement, else raise."""
    sql = clean_sql(sql)
    if not sql:
        raise UnsafeQueryError("The query is empty.")

    try:
        statements = duckdb.extract_statements(sql)
    except duckdb.Error as exc:
        raise UnsafeQueryError(f"The query could not be parsed: {exc}") from exc

    if len(statements) != 1:
        raise UnsafeQueryError("Only a single SQL statement is allowed.")
    if statements[0].type not in _ALLOWED_TYPES:
        raise UnsafeQueryError(
            f"Only read-only SELECT queries are allowed (got {statements[0].type.name})."
        )

    match = _FORBIDDEN.search(_strip_strings_and_comments(sql))
    if match:
        raise UnsafeQueryError(f"The keyword {match.group(1).upper()} is not allowed.")

    return sql
