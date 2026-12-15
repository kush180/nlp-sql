from __future__ import annotations

import io

import pandas as pd
import pytest

from nlpsql.db import Database, sanitize_name
from nlpsql.llm import _parse_generation
from nlpsql.pipeline import ask
from nlpsql.safety import UnsafeQueryError, validate_select
from nlpsql.viz import build_chart, suggest_chart

from .conftest import sql_reply


# ---------- safety ----------
@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "select * from sales;",
        "WITH t AS (SELECT 1 AS a) SELECT a FROM t",
        "```sql\nSELECT 1\n```",
        "SELECT 'drop table x' AS note",
        'SELECT 1 AS "update"',
        "SELECT REPLACE(region, 'North', 'N') AS r FROM sales",
        "select replace (region, '-', ' ') from sales",
        "SELECT UPPER(REPLACE(REPLACE(region, 'a', 'b'), 'c', 'd')) FROM sales",
        "SELECT * REPLACE (revenue * 2 AS revenue) FROM sales",
        # Ordinary column names that are also SQL command words.
        "SELECT load, use, call FROM trips",
        "SELECT AVG(load) AS avg_load FROM servers WHERE use = 'prod'",
        "SELECT region, SUM(set) FROM t GROUP BY region ORDER BY copy",
        "SELECT update, delete, insert, drop, export, import FROM audit_log",
        "WITH x AS (SELECT load FROM t) SELECT load FROM x",
        "FROM sales SELECT region",
        "-- top regions\nSELECT region FROM sales",
    ],
)
def test_allows_selects(sql):
    assert validate_select(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE sales",
        "DELETE FROM sales",
        "SELECT 1; DROP TABLE sales",
        "INSERT INTO sales VALUES (1)",
        "UPDATE sales SET revenue = 0",
        "CREATE TABLE x AS SELECT 1",
        "ATTACH 'evil.db'",
        "COPY sales TO 'out.csv'",
        "SET enable_external_access = true",
        "PRAGMA database_list",
        "CREATE OR REPLACE TABLE sales AS SELECT 1",
        "INSERT OR REPLACE INTO sales VALUES (1)",
        "SELECT REPLACE(region, 'a', 'b') FROM sales; DROP TABLE sales",
        "LOAD httpfs",
        "INSTALL httpfs",
        "USE memory",
        "CALL pragma_version()",
        "DETACH db",
        "EXPORT DATABASE 'out'",
        "/* note */ DELETE FROM sales",
        "WITH x AS (SELECT 1) DELETE FROM sales",
        "SELECT load FROM t; LOAD httpfs",
        "",
    ],
)
def test_blocks_non_selects(sql):
    with pytest.raises(UnsafeQueryError):
        validate_select(sql)


def test_external_file_access_blocked(sales_db):
    with pytest.raises(Exception):
        sales_db.run_query("SELECT * FROM read_csv('/etc/passwd')")


# ---------- db ----------
def test_sanitize_name():
    assert sanitize_name("My Sales 2024.csv") == "my_sales_2024"
    assert sanitize_name("2024 data.xlsx") == "t_2024_data"


def test_load_csv_cleans_columns_and_dates(sales_db):
    info = sales_db.tables["sales"]
    cols = dict(info.columns)
    assert info.row_count == 600
    assert "order_date" in cols and cols["order_date"].startswith("TIMESTAMP")
    assert "unit_price" in cols


def test_load_excel_multiple_sheets():
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as xw:
        pd.DataFrame({"id": [1, 2], "name": ["a", "b"]}).to_excel(xw, sheet_name="Customers", index=False)
        pd.DataFrame({"id": [1], "total": [9.5]}).to_excel(xw, sheet_name="Orders", index=False)
    db = Database()
    names = db.add_file("shop.xlsx", buf.getvalue())
    assert names == ["shop_customers", "shop_orders"]
    res = db.run_query("SELECT c.name, o.total FROM shop_customers c JOIN shop_orders o USING (id)")
    assert res.df.to_dict("records") == [{"name": "a", "total": 9.5}]


def test_duplicate_table_names_get_suffix():
    db = Database()
    db.add_dataframe("t", pd.DataFrame({"a": [1]}))
    assert db.add_dataframe("t", pd.DataFrame({"a": [2]})) == "t_2"


def test_row_limit_truncates(sales_db):
    res = sales_db.run_query("SELECT * FROM sales", row_limit=50)
    assert len(res.df) == 50 and res.truncated


def test_schema_prompt_mentions_columns(sales_db):
    prompt = sales_db.schema_prompt()
    assert "TABLE sales (600 rows)" in prompt and "revenue DOUBLE" in prompt


# ---------- llm parsing ----------
def test_parse_generation_variants():
    assert _parse_generation('{"sql": "SELECT 1", "explanation": "x"}').sql == "SELECT 1"
    assert _parse_generation('Here you go: {"sql": "SELECT 2"}').sql == "SELECT 2"
    assert _parse_generation("```sql\nSELECT 3\n```").sql == "SELECT 3"


# ---------- pipeline ----------
def test_ask_happy_path(sales_db, make_assistant):
    assistant, client = make_assistant(
        [
            sql_reply("SELECT category, SUM(revenue) AS total_revenue FROM sales GROUP BY 1 ORDER BY 2 DESC"),
            "- Electronics leads revenue.",
        ]
    )
    ans = ask(sales_db, assistant, "Revenue by category?")
    assert not ans.error
    assert list(ans.df.columns) == ["category", "total_revenue"]
    assert ans.df.iloc[0]["category"] == "Electronics"
    assert ans.insight.startswith("- Electronics")
    assert client.calls[0]["response_format"] == {"type": "json_object"}
    assert "TABLE sales" in client.calls[0]["messages"][1]["content"]


def test_ask_repairs_failed_query(sales_db, make_assistant):
    assistant, client = make_assistant(
        [sql_reply("SELECT SUM(revnue) FROM sales"), sql_reply("SELECT SUM(revenue) AS total FROM sales"), "- ok"]
    )
    ans = ask(sales_db, assistant, "Total revenue?")
    assert not ans.error and len(ans.attempts) == 2
    assert "revnue" in client.calls[1]["messages"][-1]["content"]


def test_ask_blocks_unsafe_sql_without_retry(sales_db, make_assistant):
    assistant, client = make_assistant([sql_reply("DROP TABLE sales")])
    ans = ask(sales_db, assistant, "Delete everything")
    assert ans.error.startswith("Blocked")
    assert len(client.calls) == 1
    assert "sales" in sales_db.tables and sales_db.run_query("SELECT COUNT(*) FROM sales").df.iloc[0, 0] == 600


def test_ask_unanswerable(sales_db, make_assistant):
    assistant, _ = make_assistant(['{"sql": "", "explanation": "There is no weather data."}'])
    ans = ask(sales_db, assistant, "What was the weather?")
    assert ans.error == "There is no weather data."


# ---------- viz ----------
def test_suggest_chart_types():
    assert suggest_chart(pd.DataFrame({"n": [5]})).kind == "metric"
    assert suggest_chart(pd.DataFrame({"cat": ["a", "b"], "v": [1, 2]})).kind == "bar"
    ts = pd.DataFrame({"month": pd.to_datetime(["2025-01-01", "2025-02-01"]), "v": [1, 2]})
    assert suggest_chart(ts).kind == "line"
    assert suggest_chart(pd.DataFrame({"a": [1, 2], "b": [3, 4]})).kind == "scatter"
    assert suggest_chart(pd.DataFrame()).kind == "none"


def test_build_chart_limits_categories():
    df = pd.DataFrame({"cat": [f"c{i}" for i in range(100)], "v": range(100)})
    fig = build_chart(df, suggest_chart(df))
    assert len(fig.data[0].x) == 30


# ---------- model selection ----------
def test_list_chat_models_filters_and_prefers(monkeypatch):
    from types import SimpleNamespace

    from nlpsql.llm import list_chat_models, pick_default_model

    ids = ["whisper-large-v3", "llama-3.1-8b-instant", "openai/gpt-oss-120b", "meta-llama/llama-guard-4-12b", "zeta-model"]
    client = SimpleNamespace(models=SimpleNamespace(list=lambda: SimpleNamespace(data=[SimpleNamespace(id=i) for i in ids])))
    models = list_chat_models(client=client)
    assert models == ["openai/gpt-oss-120b", "llama-3.1-8b-instant", "zeta-model"]

    monkeypatch.setenv("GROQ_MODEL", "llama-3.3-70b-versatile")  # retired model left in .env
    assert pick_default_model(models) == "openai/gpt-oss-120b"
    monkeypatch.setenv("GROQ_MODEL", "zeta-model")
    assert pick_default_model(models) == "zeta-model"


def test_model_not_found_gives_clear_error(make_assistant):
    from nlpsql.llm import LLMError

    assistant, client = make_assistant([])

    def boom(**kwargs):
        raise RuntimeError("Error code: 404 - {'error': {'code': 'model_not_found'}}")

    client.chat.completions.create = boom
    with pytest.raises(LLMError, match="Pick another model"):
        assistant.generate_sql("schema", "q")


def test_json_mode_unsupported_falls_back(make_assistant):
    assistant, client = make_assistant([sql_reply("SELECT 1")])
    real = client.chat.completions.create

    def create(**kwargs):
        if "response_format" in kwargs:
            raise RuntimeError("response_format json_object is not supported for this model")
        return real(**kwargs)

    client.chat.completions.create = create
    assert assistant.generate_sql("schema", "q").sql == "SELECT 1"


# ---------- requested charts ----------
@pytest.mark.parametrize(
    "question,kind",
    [
        ("pizza type sold percentages in a pie chart", "pie"),
        ("show revenue by region as a donut chart", "donut"),
        ("top products, horizontal bar chart please", "hbar"),
        ("monthly revenue as a line graph", "line"),
        ("revenue by category bar chart", "bar"),
        ("scatter plot of price vs quantity", "scatter"),
        ("histogram of order values", "histogram"),
        ("total revenue by region", None),
        ("what is the average order barrier", None),
    ],
)
def test_detect_requested_chart(question, kind):
    from nlpsql.viz import detect_requested_chart

    assert detect_requested_chart(question) == kind


def test_resolve_chart_honors_request_over_heuristic():
    from nlpsql.viz import resolve_chart

    df = pd.DataFrame({"pizza_type": ["veg", "cheese", "pepperoni"], "pct_sold": [20.0, 30.0, 50.0]})
    spec = resolve_chart(df, "pizza type sold percentages in a pie chart")
    assert (spec.kind, spec.x, spec.y, spec.requested) == ("pie", "pizza_type", "pct_sold", True)
    assert build_chart(df, spec).data[0].type == "pie"


def test_resolve_chart_uses_llm_choice_and_validates_columns():
    from nlpsql.viz import resolve_chart

    df = pd.DataFrame({"region": ["N", "S"], "orders": [3, 4], "revenue": [10.0, 20.0]})
    spec = resolve_chart(df, "revenue by region", {"type": "pie", "x": "region", "y": "revenue"})
    assert (spec.kind, spec.x, spec.y, spec.requested) == ("pie", "region", "revenue", False)
    # Made-up column names from the model are replaced with real ones.
    spec = resolve_chart(df, "revenue by region", {"type": "bar", "x": "nope", "y": "missing"})
    assert (spec.kind, spec.x, spec.y) == ("bar", "region", "orders")
    # The question's explicit request beats the model's choice.
    assert resolve_chart(df, "as a donut chart", {"type": "bar"}).kind == "donut"


def test_requested_chart_on_unsuitable_result_falls_back():
    from nlpsql.viz import resolve_chart

    df = pd.DataFrame({"name": ["a", "b"], "city": ["x", "y"]})  # no numeric column
    assert resolve_chart(df, "pie chart of names").kind == "none"


def test_pipeline_attaches_chart(sales_db, make_assistant):
    reply = (
        '{"sql": "SELECT category, ROUND(100.0*SUM(quantity)/SUM(SUM(quantity)) OVER (), 2) AS pct '
        'FROM sales GROUP BY 1", "explanation": "x", "chart": {"type": "pie", "x": "category", "y": "pct"}}'
    )
    assistant, _ = make_assistant([reply, "- ok"])
    ans = ask(sales_db, assistant, "share of quantity by category in a pie chart")
    assert ans.chart.kind == "pie" and ans.chart.x == "category" and ans.chart.y == "pct"
    assert round(ans.df["pct"].sum()) == 100
