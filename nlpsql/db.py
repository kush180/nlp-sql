"""DuckDB storage for uploaded datasets and safe query execution."""

from __future__ import annotations

import io
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

from .safety import validate_select

DEFAULT_ROW_LIMIT = 1000
DEFAULT_TIMEOUT_S = 30.0


class QueryTimeoutError(RuntimeError):
    pass


@dataclass
class QueryResult:
    sql: str
    df: pd.DataFrame
    truncated: bool


@dataclass
class TableInfo:
    name: str
    source: str
    row_count: int
    columns: list[tuple[str, str]] = field(default_factory=list)
    loaded_at: datetime = field(default_factory=datetime.now)


def sanitize_name(name: str) -> str:
    """Turn a file/sheet name into a safe, lowercase SQL identifier."""
    name = Path(name).stem if "." in name else name
    name = re.sub(r"[^0-9a-zA-Z_]+", "_", name).strip("_").lower()
    if not name:
        name = "table"
    if name[0].isdigit():
        name = f"t_{name}"
    return name


def _clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Give columns unique, SQL-friendly names so the LLM can reference them easily."""
    seen: dict[str, int] = {}
    new_cols = []
    for col in df.columns:
        base = re.sub(r"[^0-9a-zA-Z_]+", "_", str(col)).strip("_").lower() or "column"
        if base[0].isdigit():
            base = f"c_{base}"
        count = seen.get(base, 0)
        seen[base] = count + 1
        new_cols.append(base if count == 0 else f"{base}_{count + 1}")
    df = df.copy()
    df.columns = new_cols
    return df


def read_uploaded_file(filename: str, data: bytes) -> dict[str, pd.DataFrame]:
    """Parse a CSV/TSV/Excel/Parquet/JSON upload into one or more DataFrames keyed by name."""
    lower = filename.lower()
    buf = io.BytesIO(data)
    if lower.endswith((".xlsx", ".xlsm", ".xls")):
        sheets = pd.read_excel(buf, sheet_name=None)
        base = sanitize_name(filename)
        if len(sheets) == 1:
            return {base: next(iter(sheets.values()))}
        return {f"{base}_{sanitize_name(sheet)}": df for sheet, df in sheets.items()}
    if lower.endswith(".parquet"):
        return {sanitize_name(filename): pd.read_parquet(buf)}
    if lower.endswith((".json", ".jsonl")):
        return {sanitize_name(filename): pd.read_json(buf, lines=lower.endswith(".jsonl"))}
    if lower.endswith((".tsv", ".tab")):
        return {sanitize_name(filename): pd.read_csv(buf, sep="\t")}
    # Default: CSV with delimiter sniffing.
    return {sanitize_name(filename): pd.read_csv(buf, sep=None, engine="python")}


class Database:
    """An in-memory DuckDB database holding the user's uploaded tables.

    External file/network access is disabled and locked, so queries can only
    read the tables that were loaded through this class.
    """

    def __init__(self) -> None:
        self.conn = duckdb.connect(":memory:")
        self.conn.execute("SET enable_external_access = false")
        self.conn.execute("SET lock_configuration = true")
        self.tables: dict[str, TableInfo] = {}
        self._lock = threading.Lock()

    # ---------- loading ----------
    def _unique_name(self, name: str) -> str:
        if name not in self.tables:
            return name
        i = 2
        while f"{name}_{i}" in self.tables:
            i += 1
        return f"{name}_{i}"

    def add_dataframe(self, name: str, df: pd.DataFrame, source: str = "", replace: bool = False) -> str:
        name = sanitize_name(name)
        if not replace:
            name = self._unique_name(name)
        df = _clean_columns(df)
        # Try to turn obvious date strings into real dates so date functions work.
        for col in df.columns:
            if (df[col].dtype == object or pd.api.types.is_string_dtype(df[col])) and re.search(r"date|time|day|month|year", col):
                parsed = pd.to_datetime(df[col], errors="coerce")
                if parsed.notna().mean() > 0.9:
                    df[col] = parsed
        with self._lock:
            self.conn.register("__upload_df", df)
            self.conn.execute(f'CREATE OR REPLACE TABLE "{name}" AS SELECT * FROM __upload_df')
            self.conn.unregister("__upload_df")
            cols = self.conn.execute(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_name = ? ORDER BY ordinal_position",
                [name],
            ).fetchall()
            count = self.conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchall()[0][0]
        self.tables[name] = TableInfo(name=name, source=source or name, row_count=count, columns=cols)
        return name

    def add_file(self, filename: str, data: bytes) -> list[str]:
        return [
            self.add_dataframe(name, df, source=filename)
            for name, df in read_uploaded_file(filename, data).items()
        ]

    def drop_table(self, name: str) -> None:
        with self._lock:
            self.conn.execute(f'DROP TABLE IF EXISTS "{name}"')
        self.tables.pop(name, None)

    # ---------- introspection ----------
    def preview(self, name: str, n: int = 5) -> pd.DataFrame:
        with self._lock:
            return self.conn.execute(f'SELECT * FROM "{name}" LIMIT {int(n)}').df()

    def profile(self, name: str) -> pd.DataFrame:
        """Per-column statistics (type, nulls, distinct values, min/max/avg) for the explorer."""
        with self._lock:
            df = self.conn.execute(f'SUMMARIZE "{name}"').df()
        df = df.rename(columns={
            "column_name": "column", "column_type": "type", "approx_unique": "distinct",
            "null_percentage": "null_%", "avg": "mean",
        })
        df["null_%"] = pd.to_numeric(df["null_%"].astype(str).str.rstrip("%"), errors="coerce")
        return df[["column", "type", "distinct", "null_%", "min", "max", "mean"]]

    def top_values(self, table: str, column: str, n: int = 15) -> pd.DataFrame:
        with self._lock:
            return self.conn.execute(
                f'SELECT "{column}" AS value, COUNT(*) AS count FROM "{table}" '
                f"GROUP BY 1 ORDER BY 2 DESC LIMIT {int(n)}"
            ).df()

    def column_values(self, table: str, column: str, limit: int = 50_000) -> pd.Series:
        with self._lock:
            return self.conn.execute(f'SELECT "{column}" FROM "{table}" LIMIT {int(limit)}').df().iloc[:, 0]

    def schema_prompt(self, sample_rows: int = 3) -> str:
        """Describe every table (columns, types, sample rows) for the LLM prompt."""
        parts = []
        for info in self.tables.values():
            cols = ", ".join(f"{c} {t}" for c, t in info.columns)
            part = f"TABLE {info.name} ({info.row_count} rows)\n  COLUMNS: {cols}"
            if sample_rows:
                sample = self.preview(info.name, sample_rows)
                lines = sample.to_csv(index=False).strip().splitlines()
                part += "\n  SAMPLE ROWS (CSV):\n" + "\n".join("    " + line for line in lines)
            parts.append(part)
        return "\n\n".join(parts)

    # ---------- querying ----------
    def run_query(
        self,
        sql: str,
        row_limit: int = DEFAULT_ROW_LIMIT,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> QueryResult:
        sql = validate_select(sql)
        # A separate cursor per query, so a partially fetched result never blocks the main connection.
        cursor = self.conn.cursor()
        timer = threading.Timer(timeout_s, cursor.interrupt)
        timer.start()
        try:
            cursor.execute(sql)
            rows = cursor.fetchmany(row_limit + 1)
            columns = [d[0] for d in cursor.description]
        except duckdb.InterruptException as exc:
            raise QueryTimeoutError(f"The query took longer than {timeout_s:.0f}s and was stopped.") from exc
        finally:
            timer.cancel()
            cursor.close()
        truncated = len(rows) > row_limit
        df = pd.DataFrame(rows[:row_limit], columns=_dedupe(columns))
        return QueryResult(sql=sql, df=df, truncated=truncated)


def _dedupe(columns: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for c in columns:
        n = seen.get(c, 0)
        seen[c] = n + 1
        out.append(c if n == 0 else f"{c}_{n + 1}")
    return out
