"""FastAPI backend for the React frontend.

Run:  python server.py          (then open http://localhost:8000)

It keeps one in-memory DuckDB database for the local user, reuses the
nlpsql package for loading data, text-to-SQL with Groq, safety checks and
charts, and serves the built React app from frontend/dist.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.express as px
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from nlpsql.db import Database
from nlpsql.llm import DEFAULT_MODEL, GroqSQLAssistant, LLMError, list_chat_models, pick_default_model
from nlpsql.pipeline import Answer, generate_insight, run_sql
from nlpsql.pipeline import ask as ask_pipeline
from nlpsql.safety import UnsafeQueryError
from nlpsql.viz import CHART_LABELS, CHART_TYPES, ChartSpec, build_chart, resolve_chart, style_figure

try:  # optional: load a local .env file
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).resolve().parent
SAMPLE_PATH = ROOT / "sample_data" / "sales.csv"
DIST = ROOT / "frontend" / "dist"
NUMERIC_TYPES = ("DOUBLE", "BIGINT", "INTEGER", "FLOAT", "SMALLINT", "HUGEINT", "REAL", "TINYINT", "UBIGINT", "UINTEGER")


# ----------------------------------------------------------------- state
@dataclass
class UploadedFile:
    id: str
    name: str
    tables: list[str]
    loaded_at: datetime = field(default_factory=datetime.now)
    error: str = ""


class AppState:
    """Everything for the single local user. Reset with AppState.reset() (used by tests)."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.db = Database()
        self.files: dict[str, UploadedFile] = {}
        self.history: list[Answer] = []
        self.answers: dict[str, Answer] = {}
        self.data_version = 0
        self.api_key = ""
        self.model = ""
        self.row_limit = 1000
        self.with_insight = True
        self.assistant_factory = None  # tests inject a fake Groq client here
        self.lock = threading.RLock()

    # settings
    def key(self) -> str:
        return self.api_key or os.getenv("GROQ_API_KEY", "")

    def assistant(self) -> GroqSQLAssistant:
        if self.assistant_factory:
            return self.assistant_factory()
        if not self.key():
            raise HTTPException(400, "Add your Groq API key in Settings (or set GROQ_API_KEY in .env) to ask questions.")
        try:
            return GroqSQLAssistant(api_key=self.key(), model=self.model or DEFAULT_MODEL)
        except LLMError as exc:
            raise HTTPException(400, str(exc)) from exc


S = AppState()
_models_cache: dict[str, list[str]] = {}

app = FastAPI(title="Ask your data API")
app.add_middleware(  # lets the Vite dev server (npm run dev) call the API
    CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"], allow_headers=["*"],
)


# --------------------------------------------------------- serialization
def df_json(df: pd.DataFrame) -> dict:
    data = json.loads(df.to_json(orient="split", date_format="iso", index=False, default_handler=str))
    return {"columns": data["columns"], "rows": data["data"]}


def fig_json(fig) -> dict | None:
    return json.loads(fig.to_json()) if fig is not None else None


def chart_json(df: pd.DataFrame, spec: ChartSpec) -> dict:
    out = {"kind": spec.kind, "x": spec.x, "y": spec.y, "color": spec.color, "requested": spec.requested,
           "label": CHART_LABELS.get(spec.kind, spec.kind), "figure": None, "metric": None}
    if spec.kind == "metric":
        v = df.iloc[0, 0]
        out["metric"] = {"label": str(df.columns[0]), "value": v.item() if hasattr(v, "item") else str(v)}
    else:
        try:
            fig = build_chart(df, spec)
            out["figure"] = fig_json(style_figure(fig)) if fig is not None else None
        except Exception as exc:  # unsuitable columns for this chart
            out["error"] = str(exc)
    return out


def answer_json(a: Answer) -> dict:
    out = {
        "id": a.uid, "question": a.question, "sql": a.sql, "explanation": a.explanation,
        "insight": a.insight, "error": a.error, "ok": a.ok, "truncated": a.truncated,
        "elapsed_s": round(a.elapsed_s, 2), "created_at": a.created_at.isoformat(timespec="seconds"),
        "tables": a.tables, "model": a.model, "attempts": len(a.attempts),
        "result": None, "chart": None,
    }
    if a.ok:
        out["result"] = df_json(a.df)
        out["chart"] = chart_json(a.df, a.chart or resolve_chart(a.df, a.question, a.llm_chart))
    return out


def table_json(name: str) -> dict:
    info = S.db.tables[name]
    source = next((f.name for f in S.files.values() if name in f.tables), info.source)
    return {"name": name, "source": source, "rows": info.row_count,
            "columns": [{"name": c, "type": t} for c, t in info.columns],
            "loaded_at": info.loaded_at.isoformat(timespec="seconds")}


def state_json() -> dict:
    ok = sum(a.ok for a in S.history)
    return {
        "data_version": S.data_version,
        "tables": [table_json(n) for n in S.db.tables],
        "files": [{"id": f.id, "name": f.name, "tables": f.tables, "error": f.error} for f in S.files.values()],
        "settings": {"model": S.model or DEFAULT_MODEL, "row_limit": S.row_limit, "with_insight": S.with_insight,
                     "has_key": bool(S.key()), "key_from_env": bool(os.getenv("GROQ_API_KEY")) and not S.api_key},
        "stats": {"queries": len(S.history), "successful": ok,
                  "avg_time": round(sum(a.elapsed_s for a in S.history) / len(S.history), 2) if S.history else 0},
        "recent": [{"id": a.uid, "question": a.question, "ok": a.ok, "rows": len(a.df) if a.ok else 0,
                    "elapsed_s": round(a.elapsed_s, 2), "created_at": a.created_at.isoformat(timespec="seconds")}
                   for a in reversed(S.history[-6:])],
    }


def _data_changed() -> None:
    S.data_version += 1  # the frontend starts a new AI Analyst chat when this changes


# ------------------------------------------------------------- endpoints
@app.get("/api/state")
def get_state():
    return state_json()


class Settings(BaseModel):
    api_key: str | None = None
    model: str | None = None
    row_limit: int | None = None
    with_insight: bool | None = None


@app.put("/api/settings")
def put_settings(body: Settings):
    if body.api_key is not None:
        S.api_key = body.api_key.strip()
    if body.model:
        S.model = body.model
    if body.row_limit:
        S.row_limit = max(10, min(100_000, body.row_limit))
    if body.with_insight is not None:
        S.with_insight = body.with_insight
    return state_json()


@app.get("/api/models")
def get_models():
    key = S.key()
    if not key:
        return {"models": [], "error": "No Groq API key yet."}
    try:
        if key not in _models_cache:
            _models_cache[key] = list_chat_models(key)
        models = _models_cache[key]
    except LLMError as exc:
        return {"models": [], "error": str(exc)}
    if (S.model or DEFAULT_MODEL) not in models and models:
        S.model = pick_default_model(models)
    return {"models": models, "selected": S.model or DEFAULT_MODEL}


@app.post("/api/files")
async def upload_files(files: list[UploadFile] = File(...)):
    loaded = []
    for up in files:
        fid = uuid.uuid4().hex[:10]
        data = await up.read()
        with S.lock:
            try:
                tables = S.db.add_file(up.filename or "upload.csv", data)
                S.files[fid] = UploadedFile(fid, up.filename or "upload.csv", tables)
                loaded.append({"name": up.filename, "tables": tables})
            except Exception as exc:
                S.files[fid] = UploadedFile(fid, up.filename or "upload.csv", [], error=str(exc))
                loaded.append({"name": up.filename, "error": str(exc)})
    _data_changed()
    return {"loaded": loaded, "state": state_json()}


@app.post("/api/sample")
def load_sample():
    with S.lock:
        if not any(f.id == "sample" for f in S.files.values()):
            S.files["sample"] = UploadedFile("sample", "sales.csv (sample)", S.db.add_file("sales.csv", SAMPLE_PATH.read_bytes()))
            _data_changed()
    return state_json()


@app.delete("/api/files/{fid}")
def delete_file(fid: str):
    with S.lock:
        f = S.files.pop(fid, None)
        if not f:
            raise HTTPException(404, "File not found.")
        for t in f.tables:
            S.db.drop_table(t)
        _data_changed()
    return state_json()


@app.delete("/api/data")
def clear_data():
    with S.lock:
        for t in list(S.db.tables):
            S.db.drop_table(t)
        S.files.clear()
        _data_changed()
    return state_json()


def _table(name: str):
    if name not in S.db.tables:
        raise HTTPException(404, f"Table {name} not found.")
    return S.db.tables[name]


@app.get("/api/tables/{name}/profile")
def table_profile(name: str):
    _table(name)
    return df_json(S.db.profile(name))


@app.get("/api/tables/{name}/preview")
def table_preview(name: str, n: int = 25):
    _table(name)
    return df_json(S.db.preview(name, max(1, min(n, 500))))


@app.get("/api/tables/{name}/columns/{column}")
def column_profile(name: str, column: str):
    info = _table(name)
    types = dict(info.columns)
    if column not in types:
        raise HTTPException(404, f"Column {column} not found.")
    ctype = types[column]
    if ctype in NUMERIC_TYPES or ctype.startswith(("DECIMAL", "TIMESTAMP", "DATE")):
        fig = px.histogram(S.db.column_values(name, column), nbins=40)
        fig.update_layout(showlegend=False, xaxis_title=column, yaxis_title="rows")
    else:
        top = S.db.top_values(name, column)
        fig = px.bar(top, x="count", y="value", orientation="h")
        fig.update_yaxes(autorange="reversed", title=None, type="category")
    return {"type": ctype, "figure": fig_json(style_figure(fig, height=360))}


@app.get("/api/suggestions")
def suggestions():
    out: list[str] = []
    for info in list(S.db.tables.values())[:2]:
        types = dict(info.columns)
        cats = [c for c, t in types.items() if t == "VARCHAR"]
        nums = [c for c, t in types.items() if t in NUMERIC_TYPES and not c.endswith("id")]
        dates = [c for c, t in types.items() if t.startswith(("TIMESTAMP", "DATE"))]
        h = lambda c: c.replace("_", " ")  # noqa: E731
        if cats and nums:
            out.append(f"Top 5 {h(cats[0])} by total {h(nums[-1])}")
            out.append(f"Share of {h(nums[-1])} by {h(cats[-1])} as a pie chart")
        if dates and nums:
            out.append(f"Monthly {h(nums[-1])} trend as a line chart")
        out.append(f"How many rows are in {info.name}?")
    return out[:4]


class AskBody(BaseModel):
    question: str
    context: list[str] = []  # ids of earlier answers in the current chat, for follow-ups


@app.post("/api/ask")
def ask(body: AskBody):
    if not S.db.tables:
        raise HTTPException(400, "Load a dataset first.")
    question = body.question.strip()
    if not question:
        raise HTTPException(400, "Ask a question.")
    assistant = S.assistant()
    history = [(S.answers[i].question, S.answers[i].sql) for i in body.context if i in S.answers and S.answers[i].ok]
    answer = ask_pipeline(S.db, assistant, question, history=history,
                          row_limit=S.row_limit, with_insight=S.with_insight)
    S.answers[answer.uid] = answer
    S.history.append(answer)
    return answer_json(answer)


def _answer(aid: str) -> Answer:
    if aid not in S.answers:
        raise HTTPException(404, "Answer not found.")
    return S.answers[aid]


class SqlBody(BaseModel):
    sql: str


@app.post("/api/answers/{aid}/sql")
def rerun_sql(aid: str, body: SqlBody):
    a = _answer(aid)
    a.attempts.append(body.sql)
    try:
        run_sql(S.db, a, body.sql, S.row_limit)
        a.error = ""
        if S.with_insight and (S.key() or S.assistant_factory):
            a.insight = generate_insight(S.assistant(), a)
    except UnsafeQueryError as exc:
        a.error = f"Blocked: {exc}"
    except HTTPException:
        raise
    except Exception as exc:
        a.error = str(exc)
    return answer_json(a)


class ChartBody(BaseModel):
    kind: str
    x: str | None = None
    y: str | None = None


@app.post("/api/answers/{aid}/chart")
def rechart(aid: str, body: ChartBody):
    a = _answer(aid)
    if not a.ok:
        raise HTTPException(400, "This answer has no results.")
    if body.kind not in CHART_TYPES + ["none"]:
        raise HTTPException(400, f"Unknown chart type {body.kind}.")
    cols = list(a.df.columns)
    spec = ChartSpec(body.kind, x=body.x if body.x in cols else None, y=body.y if body.y in cols else None)
    return chart_json(a.df, spec)


@app.get("/api/history")
def get_history():
    return [answer_json(a) for a in reversed(S.history)]


@app.get("/api/history/{aid}")
def get_answer(aid: str):
    return answer_json(_answer(aid))


@app.delete("/api/history")
def clear_history():
    S.history.clear()
    return state_json()


@app.get("/api/chart-types")
def chart_types():
    return [{"kind": k, "label": CHART_LABELS[k]} for k in CHART_TYPES + ["none"]]


@app.exception_handler(Exception)
async def unhandled(_, exc: Exception):
    return JSONResponse(status_code=500, content={"detail": f"Server error: {exc}"})


# ------------------------------------------------- built React frontend
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        file = DIST / path
        if path and file.is_file():
            return FileResponse(file)
        return FileResponse(DIST / "index.html")
else:
    @app.get("/")
    def no_frontend():
        return JSONResponse({"detail": "Frontend not built. Run: cd frontend && npm install && npm run build"})


if __name__ == "__main__":
    import webbrowser

    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    if os.getenv("OPEN_BROWSER", "1") == "1":
        threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    uvicorn.run(app, host="127.0.0.1", port=port)
