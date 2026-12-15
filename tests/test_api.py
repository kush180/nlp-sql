"""Exercise the FastAPI backend with a fake Groq client."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import server
from nlpsql.llm import GroqSQLAssistant

from .conftest import FakeGroqClient, sql_reply

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data" / "sales.csv"


@pytest.fixture
def client():
    server.S.reset()
    return TestClient(server.app)


def fake(replies):
    c = FakeGroqClient(replies)
    server.S.assistant_factory = lambda: GroqSQLAssistant(client=c, model="fake")
    return c


def test_upload_profile_and_remove(client):
    r = client.post("/api/files", files=[("files", ("my sales.csv", SAMPLE.read_bytes(), "text/csv"))])
    assert r.status_code == 200
    state = r.json()["state"]
    assert state["tables"][0]["name"] == "my_sales" and state["tables"][0]["rows"] == 600
    assert state["data_version"] == 1

    prof = client.get("/api/tables/my_sales/profile").json()
    assert len(prof["rows"]) == 8 and prof["columns"][0] == "column"
    assert len(client.get("/api/tables/my_sales/preview?n=7").json()["rows"]) == 7
    col = client.get("/api/tables/my_sales/columns/region").json()
    assert col["type"] == "VARCHAR" and col["figure"]["data"][0]["type"] == "bar"
    assert client.get("/api/suggestions").json()

    fid = state["files"][0]["id"]
    state = client.delete(f"/api/files/{fid}").json()
    assert state["tables"] == [] and state["data_version"] == 2


def test_ask_flow(client):
    client.post("/api/sample")
    fake([
        sql_reply("SELECT region, SUM(revenue) AS total FROM sales GROUP BY 1 ORDER BY 2 DESC"),
        "- West is lowest.",
        '{"sql": "SELECT category, SUM(quantity) AS units FROM sales GROUP BY 1", "explanation": "x",'
        ' "chart": {"type": "pie", "x": "category", "y": "units"}}',
        "- ok",
        sql_reply("DROP TABLE sales"),
    ])
    a = client.post("/api/ask", json={"question": "Revenue by region"}).json()
    assert a["ok"] and a["result"]["columns"] == ["region", "total"] and len(a["result"]["rows"]) == 4
    assert a["chart"]["kind"] == "bar" and a["chart"]["figure"]["data"][0]["type"] == "bar"
    assert a["insight"] == "- West is lowest."

    b = client.post("/api/ask", json={"question": "Units by category in a pie chart", "context": [a["id"]]}).json()
    assert b["chart"]["kind"] == "pie" and b["chart"]["requested"]

    c = client.post("/api/ask", json={"question": "delete it"}).json()
    assert not c["ok"] and c["error"].startswith("Blocked")

    # Edit SQL, change chart type
    r = client.post(f"/api/answers/{a['id']}/sql", json={"sql": "SELECT COUNT(*) AS n FROM sales"}).json()
    assert r["ok"] and r["chart"]["kind"] == "metric" and r["chart"]["metric"]["value"] == 600
    ch = client.post(f"/api/answers/{b['id']}/chart", json={"kind": "donut", "x": "category", "y": "units"}).json()
    assert ch["figure"]["data"][0]["hole"] == 0.45

    hist = client.get("/api/history").json()
    assert [h["question"] for h in hist] == ["delete it", "Units by category in a pie chart", "Revenue by region"]
    st = client.get("/api/state").json()
    assert st["stats"]["queries"] == 3 and st["stats"]["successful"] == 2
    assert client.delete("/api/history").json()["stats"]["queries"] == 0


def test_ask_needs_data_and_key(client, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert client.post("/api/ask", json={"question": "x"}).status_code == 400
    client.post("/api/sample")
    r = client.post("/api/ask", json={"question": "x"})
    assert r.status_code == 400 and "Groq API key" in r.json()["detail"]
    st = client.put("/api/settings", json={"api_key": "gsk_test", "row_limit": 50}).json()
    assert st["settings"]["has_key"] and st["settings"]["row_limit"] == 50
