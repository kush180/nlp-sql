"""Drive the Streamlit app headlessly with a fake Groq client."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from nlpsql.llm import GroqSQLAssistant

from .conftest import FakeGroqClient, sql_reply

APP = str(Path(__file__).resolve().parents[1] / "app.py")

REPLIES = [
    sql_reply(
        "SELECT region, SUM(revenue) AS total_revenue FROM sales GROUP BY region ORDER BY total_revenue DESC",
        "Total revenue per region.",
    ),
    "- The top region leads total revenue.",
    '{"sql": "SELECT category, SUM(quantity) AS units FROM sales GROUP BY 1", "explanation": "Units per category.",'
    ' "chart": {"type": "pie", "x": "category", "y": "units"}}',
    "- Stationery sells the most units.",
    sql_reply("DROP TABLE sales"),
]


def _factory():
    client = FakeGroqClient([])
    client.replies = _factory.replies  # shared across reruns
    return GroqSQLAssistant(client=client, model="fake")


def _button(at, label, sidebar=False):
    buttons = at.sidebar.button if sidebar else at.button
    return next(b for b in buttons if b.label == label)


def _goto(at, page):
    next(b for b in at.sidebar.button if b.key == f"nav-{page}").click().run()
    assert not at.exception, at.exception


def _html(at) -> str:
    return " ".join(m.value for m in at.markdown)


def test_pages_render_without_data():
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert not at.exception
    assert "No data yet" in _html(at)
    for page in ["Data Explorer", "AI Analyst", "Query History"]:
        _goto(at, page)
    assert "No queries yet" in _html(at)


def test_app_end_to_end():
    _factory.replies = list(REPLIES)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    _button(at, "Sample", sidebar=True).click().run()
    assert "sales" in at.session_state.db.tables
    assert "600" in _html(at)  # dashboard row count

    _goto(at, "Data Explorer")
    assert any(df.value.shape[0] == 8 for df in at.dataframe)  # one profile row per column

    _goto(at, "AI Analyst")
    at.session_state.assistant_factory = _factory
    at.chat_input[0].set_value("Revenue by region?").run()
    assert not at.exception, at.exception
    first = at.session_state.answers[0]
    assert list(first.df.columns) == ["region", "total_revenue"] and len(first.df) == 4
    assert first.chart.kind == "bar"
    assert "top region" in _html(at)

    at.chat_input[0].set_value("Units by category in a pie chart").run()
    assert not at.exception, at.exception
    answers = at.session_state.answers
    assert [a.question for a in answers] == ["Revenue by region?", "Units by category in a pie chart"]
    assert answers[1].chart.kind == "pie" and answers[1].chart.requested
    users = [m.value for m in at.markdown if m.value.startswith("**")]
    assert users == ["**Revenue by region?**", "**Units by category in a pie chart**"]  # newest last

    # Unsafe SQL from the model is blocked and logged as failed.
    at.chat_input[0].set_value("delete everything").run()
    assert at.session_state.answers[-1].error.startswith("Blocked")

    _goto(at, "Query History")
    assert len(at.session_state.history) == 3
    assert len([e for e in at.main.expander if "·" in e.label]) == 3
    assert "67% success rate" in _html(at)  # 2 of 3 successful

    _goto(at, "Dashboard")
    assert "Revenue by region?" in _html(at)

    # Clearing the data clears the chat but keeps Query History.
    _button(at, "Clear all", sidebar=True).click().run()
    assert not at.exception
    assert at.session_state.answers == [] and not at.session_state.db.tables
    assert len(at.session_state.history) == 3
