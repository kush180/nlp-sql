"""Checks that keep generated SQL read-only."""

from __future__ import annotations

import re

import duckdb


class UnsafeQueryError(ValueError):
    """Raised when a query is not a single read-only SELECT statement."""


_ALLOWED_TYPES = {duckdb.StatementType.SELECT}

# Belt-and-braces check on top of the parser: the statement must not *start*
# with a command keyword. Only the leading word is checked, because DuckDB
# accepts almost all of these words as ordinary column names (load, use, call,
# set, copy, ...). Inside a single SELECT statement they can only be
# identifiers or harmless syntax such as the REPLACE() string function, so
# matching them anywhere blocked valid queries. The parser's statement-type
# check above is what actually keeps queries read-only.
_FORBIDDEN_LEADING = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "REPLACE",
    "TRUNCATE", "ATTACH", "DETACH", "COPY", "EXPORT", "IMPORT", "INSTALL",
    "LOAD", "PRAGMA", "SET", "RESET", "CALL", "CHECKPOINT", "VACUUM", "GRANT",
    "REVOKE", "USE", "MERGE", "UPSERT", "BEGIN", "COMMIT", "ROLLBACK",
}
_LEADING_WORD = re.compile(r"^[\s(]*([A-Za-z_]+)")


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

    lead = _LEADING_WORD.match(_strip_strings_and_comments(sql))
    if lead and lead.group(1).upper() in _FORBIDDEN_LEADING:
        raise UnsafeQueryError(f"The keyword {lead.group(1).upper()} is not allowed.")

    return sql
