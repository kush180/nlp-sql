"""Checks on the accuracy eval itself, so the reported figure can be trusted."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from evals.compare import results_match
from evals.run_eval import GoldAssistant, build_db, expand_gold, load_questions, run_once


def df(rows, cols):
    return pd.DataFrame(rows, columns=cols)


def test_column_names_and_order_do_not_matter():
    gold = df([("A", 10.0), ("B", 20.0)], ["category", "sum"])
    pred = df([(20.0, "B"), (10.0, "A")], ["total_revenue", "cat"])
    assert results_match(gold, pred)
    assert results_match(gold, pred, strict=True)


def test_order_matters_only_when_asked():
    gold = df([("A", 2), ("B", 1)], ["x", "y"])
    pred = df([("B", 1), ("A", 2)], ["x", "y"])
    assert results_match(gold, pred, ordered=False)
    assert not results_match(gold, pred, ordered=True)


def test_extra_columns_only_in_relaxed_mode():
    gold = df([("Phone",)], ["product"])
    pred = df([("Phone", 214507.56)], ["product", "revenue"])
    assert results_match(gold, pred)
    assert not results_match(gold, pred, strict=True)


def test_numeric_tolerance_allows_rounding_but_not_wrong_values():
    gold = df([(82.6271,)], ["pct"])
    assert results_match(gold, df([(82.63,)], ["p"]))
    assert results_match(gold, df([(82.6,)], ["p"]))
    assert not results_match(gold, df([(0.826271,)], ["p"]))  # a fraction is not a percentage
    assert not results_match(gold, df([(83.0,)], ["p"]))
    big = df([(511_062.99,)], ["s"])
    assert results_match(big, df([(511_063,)], ["s"]))
    assert not results_match(big, df([(510_000,)], ["s"]))


def test_dates_text_and_row_counts():
    gold = df([(pd.Timestamp("2025-03-01"), 1.0)], ["m", "r"])
    assert results_match(gold, df([("2025-03", 1.0)], ["month", "r"]))
    assert results_match(gold, df([(dt.date(2025, 3, 1), 1.0)], ["month", "r"]))
    assert results_match(df([("North",)], ["r"]), df([("north",)], ["r"]))
    assert not results_match(df([("A",), ("B",)], ["c"]), df([("A",)], ["c"]))


def test_rows_must_line_up_across_columns():
    gold = df([("A", 1), ("B", 2)], ["k", "v"])
    swapped = df([("A", 2), ("B", 1)], ["k", "v"])  # same column values, wrong pairing
    assert not results_match(gold, swapped)


def test_placeholders_expand_to_variants():
    sqls = expand_gold(["SELECT {month} AS m FROM sales"])
    assert len(sqls) > 1 and all("{month}" not in s for s in sqls)


@pytest.fixture(scope="module")
def spec():
    return load_questions()


def test_question_set_is_well_formed(spec):
    qs = spec["questions"]
    assert 30 <= len(qs) <= 50
    assert len({q["id"] for q in qs}) == len(qs)
    assert len({q["question"] for q in qs}) == len(qs)
    for q in qs:
        assert q.get("expect_no_sql") or q["gold"], q["id"]


def test_gold_sql_scores_100_percent(spec):
    """Feeding the gold SQL through the real pipeline must score every question correct."""
    db = build_db(spec)
    records = run_once(db, GoldAssistant(spec["questions"]), spec["questions"], delay=0)
    failed = [r["id"] for r in records if not (r["strict"] and r["relaxed"])]
    assert failed == []


def test_wrong_sql_is_scored_wrong(spec):
    """A plausible but wrong query (wrong filter) must not be counted as correct."""
    q = next(q for q in spec["questions"] if q["id"] == "q09")
    wrong = GoldAssistant([q])
    wrong.by_question[q["question"]] = "SELECT SUM(revenue) FROM sales WHERE category = 'Furniture'"
    records = run_once(build_db(spec), wrong, [q], delay=0)
    assert records[0]["status"] == "wrong_result"
