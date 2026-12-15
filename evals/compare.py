"""Result comparison for execution accuracy.

A predicted result matches a gold result when both have the same rows, with
these allowances, which are the usual ones for text-to-SQL execution accuracy:

- Column names and column order do not matter (columns are matched by values).
- Row order matters only when the question asks for an order (``ordered``).
- Numbers match within 0.051 absolute or 0.01% relative, so rounding a
  percentage to 1 decimal or a large sum to whole units still counts.
- Text matches case-insensitively; dates and timestamps compare by their
  calendar value, and a 'YYYY-MM' string equals the first day of that month.
- In *relaxed* mode the prediction may carry extra columns (for example the
  revenue next to "which product sold most"); *strict* mode needs exactly the
  gold columns.
"""

from __future__ import annotations

import datetime as dt
import math
import re
from decimal import Decimal
from itertools import product as cartesian

import pandas as pd

ABS_TOL = 0.051
REL_TOL = 1e-4
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")
_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:[ T]00:00:00(?:\.0+)?)?$")


def normalize(value):
    """Turn a cell into None, a float, or a lowercase string."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    try:
        if value is pd.NaT or (not isinstance(value, (str, bytes)) and pd.isna(value)):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float, Decimal)) or hasattr(value, "dtype") and getattr(value.dtype, "kind", "") in "iuf":
        return float(value)
    if isinstance(value, (pd.Timestamp, dt.datetime)):
        ts = pd.Timestamp(value)
        return ts.strftime("%Y-%m-%d") if ts == ts.normalize() else ts.isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    text = str(value).strip()
    m = _MONTH.match(text)
    if m:
        return f"{m.group(1)}-{m.group(2)}-01"
    m = _DATE.match(text)
    if m:
        return m.group(1)
    return text.lower()


def cells_equal(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL)
    return a == b


def _rows(df: pd.DataFrame) -> list[tuple]:
    return [tuple(normalize(v) for v in row) for row in df.itertuples(index=False, name=None)]


def _multiset_equal(a: list[tuple], b: list[tuple]) -> bool:
    """True if every row of a pairs off with an equal row of b (tolerant, any order)."""
    if len(a) != len(b):
        return False
    unused = list(range(len(b)))
    for row in a:
        for k, j in enumerate(unused):
            if all(cells_equal(x, y) for x, y in zip(row, b[j])):
                del unused[k]
                break
        else:
            return False
    return True


def _ordered_equal(a: list[tuple], b: list[tuple]) -> bool:
    return len(a) == len(b) and all(
        all(cells_equal(x, y) for x, y in zip(ra, rb)) for ra, rb in zip(a, b)
    )


def results_match(gold: pd.DataFrame, pred: pd.DataFrame, ordered: bool = False, strict: bool = False) -> bool:
    """Does pred hold the same answer as gold? See the module docstring for the rules."""
    if len(gold) != len(pred):
        return False
    g_cols, p_cols = gold.shape[1], pred.shape[1]
    if p_cols < g_cols or (strict and p_cols != g_cols):
        return False
    g_rows, p_rows = _rows(gold), _rows(pred)
    g_by_col = [[r[i] for r in g_rows] for i in range(g_cols)]
    p_by_col = [[r[j] for r in p_rows] for j in range(p_cols)]

    # Candidate prediction columns for each gold column: same values (as a multiset,
    # or in the same positions when order matters).
    same = _ordered_equal if ordered else _multiset_equal
    candidates = []
    for gc in g_by_col:
        cands = [j for j, pc in enumerate(p_by_col) if same([(v,) for v in gc], [(v,) for v in pc])]
        if not cands:
            return False
        candidates.append(cands)

    for mapping in cartesian(*candidates):
        if len(set(mapping)) != len(mapping):
            continue
        projected = [tuple(r[j] for j in mapping) for r in p_rows]
        if same(g_rows, projected):
            return True
    return False
