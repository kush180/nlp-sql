"""The four sections of the app: Dashboard, Data Explorer, AI Analyst and Query History."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import plotly.express as px
import streamlit as st
import streamlit.components.v1 as components

from nlpsql.pipeline import Answer, generate_insight, run_sql
from nlpsql.pipeline import ask as ask_pipeline
from nlpsql.safety import UnsafeQueryError
from nlpsql.viz import CHART_LABELS, CHART_TYPES, ChartSpec, build_chart, resolve_chart

from . import state
from .theme import (
    ACCENT, DANGER, PRIMARY, SUCCESS, WARNING, chip, empty_state, esc, kpi_card, page_header,
    section_title, style_figure,
)

# ----------------------------------------------------------------- helpers


def _fmt_int(n: int) -> str:
    return f"{n:,}"


def _ago(ts: datetime) -> str:
    secs = (datetime.now() - ts).total_seconds()
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)} min ago"
    if secs < 86400:
        return f"{int(secs // 3600)} h ago"
    return ts.strftime("%d %b %H:%M")


def _source_of(table: str) -> str:
    for fid, names in st.session_state.file_tables.items():
        if table in names:
            return st.session_state.file_names.get(fid, table)
    return state.db().tables[table].source


def _ask(question: str) -> None:
    """Callback used by suggestion and 'ask again' buttons."""
    st.session_state.pending_question = question
    st.session_state.nav = "AI Analyst"


def _suggestions() -> list[str]:
    """A few starter questions built from the loaded tables' columns."""
    out: list[str] = []
    for info in list(state.db().tables.values())[:2]:
        types = dict(info.columns)
        cats = [c for c, t in types.items() if t == "VARCHAR"]
        nums = [c for c, t in types.items() if t in ("DOUBLE", "BIGINT", "INTEGER", "FLOAT", "DECIMAL") and not c.endswith("id")]
        dates = [c for c, t in types.items() if t.startswith(("TIMESTAMP", "DATE"))]
        if cats and nums:
            out.append(f"Top 5 {cats[0].replace('_', ' ')} by total {nums[-1].replace('_', ' ')}")
            out.append(f"Share of {nums[-1].replace('_', ' ')} by {cats[-1].replace('_', ' ')} as a pie chart")
        if dates and nums:
            out.append(f"Monthly {nums[-1].replace('_', ' ')} trend as a line chart")
        out.append(f"How many rows are in {info.name}?")
    return out[:4]


# ----------------------------------------------------------- result block


def render_chart(answer: Answer, key: str) -> None:
    df = answer.df
    spec = answer.chart or resolve_chart(df, answer.question, answer.llm_chart)
    if spec.kind == "metric":
        value = df.iloc[0, 0]
        shown = f"{value:,.2f}" if isinstance(value, float) else (f"{value:,}" if isinstance(value, int) else str(value))
        st.markdown(kpi_card(str(df.columns[0]).replace("_", " ").title(), shown, "✦", "Single value result"), unsafe_allow_html=True)
        return
    cols = list(df.columns)
    kinds = CHART_TYPES + ["none"]
    y_opts = [None] + cols
    with st.popover("Chart options", icon=":material/tune:"):
        kind = st.selectbox(
            "Type", kinds, index=kinds.index(spec.kind) if spec.kind in kinds else len(kinds) - 1,
            format_func=CHART_LABELS.get, key=f"kind-{key}",
        )
        x = st.selectbox("X / labels", cols, index=cols.index(spec.x) if spec.x in cols else 0, key=f"x-{key}")
        y = st.selectbox("Y / values", y_opts, index=y_opts.index(spec.y) if spec.y in cols else 0, key=f"y-{key}")
    unchanged = (kind, x, y) == (spec.kind, spec.x, spec.y)
    chosen = ChartSpec(kind, x=x, y=y, color=spec.color if unchanged else None)
    if unchanged and spec.requested:
        st.caption(f"📊 {CHART_LABELS[spec.kind]} chart, as requested")
    try:
        fig = build_chart(df, chosen)
    except Exception as exc:
        st.caption(f"Chart unavailable for these columns: {exc}")
        return
    if fig is not None:
        st.plotly_chart(style_figure(fig), width="stretch", key=f"chart-{key}")
    else:
        st.caption("No chart for this result. Pick a type under Chart options.")


def render_result(answer: Answer, key: str, editable: bool = True) -> None:
    """Insight, chart, table and SQL for one answer."""
    meta = []
    if answer.ok:
        meta.append(chip(f"{len(answer.df):,} rows" + (" (limited)" if answer.truncated else ""), "ok"))
    if answer.elapsed_s:
        meta.append(chip(f"{answer.elapsed_s:.1f}s", "cyan"))
    if answer.chart and answer.chart.kind not in ("none", "metric"):
        meta.append(chip(CHART_LABELS.get(answer.chart.kind, answer.chart.kind), "info"))
    if answer.explanation:
        st.markdown(f'<div class="nlp-muted" style="margin-bottom:8px">{esc(answer.explanation)}</div>', unsafe_allow_html=True)
    if meta:
        st.markdown(" ".join(meta), unsafe_allow_html=True)

    if answer.error:
        st.error(answer.error, icon="⚠️")
    if answer.ok and answer.insight:
        with st.container(key=f"insight-{key}"):
            st.markdown('<div class="nlp-insight-title">✦ Insights</div>', unsafe_allow_html=True)
            st.markdown(answer.insight)

    tab_names = (["📈 Chart", "▦ Table"] if answer.ok else []) + ["</> SQL"]
    tabs = st.tabs(tab_names)
    if answer.ok:
        with tabs[0]:
            render_chart(answer, key)
        with tabs[1]:
            st.dataframe(answer.df, width="stretch", hide_index=True, height=min(420, 38 + 35 * len(answer.df)))
            st.download_button(
                "Download CSV", answer.df.to_csv(index=False).encode(), file_name="result.csv",
                mime="text/csv", key=f"dl-{key}", icon=":material/download:",
            )
    with tabs[-1]:
        if not editable or not answer.sql:
            st.code(answer.sql or "-- no SQL was generated", language="sql")
            return
        edited = st.text_area(
            "SQL", answer.sql, height=max(110, 24 * (answer.sql.count("\n") + 2)),
            key=f"sql-{key}", label_visibility="collapsed",
        )
        if st.button("Run edited SQL", key=f"run-{key}", icon=":material/play_arrow:",
                     disabled=edited.strip() == answer.sql.strip()):
            answer.attempts.append(edited)
            try:
                run_sql(state.db(), answer, edited, st.session_state.row_limit)
                answer.error = ""
                assistant = state.get_assistant()
                if st.session_state.with_insight and assistant:
                    answer.insight = generate_insight(assistant, answer)
            except UnsafeQueryError as exc:
                answer.error = f"Blocked: {exc}"
            except Exception as exc:
                answer.error = str(exc)
            st.rerun()


# ------------------------------------------------------------------ pages


def dashboard() -> None:
    page_header("Overview", "Dashboard", "Your datasets and recent questions at a glance.")
    db = state.db()
    tables = list(db.tables.values())
    history: list[Answer] = st.session_state.history
    files = [f for f, names in st.session_state.file_tables.items() if names]
    ok = sum(a.ok for a in history)

    cards = [
        kpi_card("Datasets", _fmt_int(len(files)), "🗂️", "files loaded", PRIMARY),
        kpi_card("Tables", _fmt_int(len(tables)), "▦", "in DuckDB", ACCENT),
        kpi_card("Rows", _fmt_int(sum(t.row_count for t in tables)), "≡", f"{sum(len(t.columns) for t in tables)} columns", "#F472B6"),
        kpi_card("Queries", _fmt_int(len(history)), "✦",
                 f"{ok / len(history):.0%} successful" if history else "none yet", SUCCESS),
    ]
    for col, card in zip(st.columns(4), cards):
        col.markdown(card, unsafe_allow_html=True)
    st.write("")

    if not tables:
        empty_state("📂", "No data yet", "Upload CSV, Excel, Parquet or JSON files in the sidebar, or try the sample dataset.")
        st.write("")
        c = st.columns([1, 1, 1])[1]
        c.button("Load sample dataset", type="primary", width="stretch", on_click=state.load_sample, icon=":material/dataset:")
        return

    left, right = st.columns([1.25, 1], gap="medium")
    with left, st.container(border=True):
        section_title("Tables", "▦")
        rows = []
        for t in tables:
            rows.append(
                f'<div class="nlp-row"><div class="nlp-row-main"><div class="nlp-row-title">{esc(t.name)}</div>'
                f'<div class="nlp-row-sub">{esc(_source_of(t.name))} · loaded {_ago(t.loaded_at)}</div></div>'
                f'<div>{chip(f"{t.row_count:,} rows", "cyan")} {chip(f"{len(t.columns)} cols", "info")}</div></div>'
            )
        st.markdown("".join(rows), unsafe_allow_html=True)
        if len(tables) > 1:
            fig = px.bar(pd.DataFrame({"table": [t.name for t in tables], "rows": [t.row_count for t in tables]}),
                         x="rows", y="table", orientation="h")
            st.plotly_chart(style_figure(fig, height=60 + 34 * len(tables)), width="stretch", key="dash-rows")
        st.button("Explore data", on_click=state.go_to, args=("Data Explorer",), icon=":material/table_view:")

    with right, st.container(border=True):
        section_title("Recent queries", "↺")
        if not history:
            st.markdown('<div class="nlp-muted">No questions yet. Ask one in the AI Analyst.</div>', unsafe_allow_html=True)
        rows = []
        for a in reversed(history[-6:]):
            status = chip(f"{len(a.df):,} rows", "ok") if a.ok else chip("failed", "err")
            rows.append(
                f'<div class="nlp-row"><div class="nlp-row-main"><div class="nlp-row-title">{esc(a.question)}</div>'
                f'<div class="nlp-row-sub">{_ago(a.created_at)} · {a.elapsed_s:.1f}s</div></div><div>{status}</div></div>'
            )
        st.markdown("".join(rows), unsafe_allow_html=True)
        st.write("")
        c1, c2 = st.columns(2)
        c1.button("Ask a question", type="primary", on_click=state.go_to, args=("AI Analyst",), width="stretch",
                  icon=":material/auto_awesome:")
        if history:
            c2.button("Full history", on_click=state.go_to, args=("Query History",), width="stretch",
                      icon=":material/history:")


def data_explorer() -> None:
    page_header("Data", "Data Explorer", "Browse uploaded files, inspect columns, data types and sample rows.")
    db = state.db()
    if not db.tables:
        empty_state("▦", "Nothing to explore yet", "Upload a dataset in the sidebar to see its tables here.")
        return

    names = list(db.tables)
    if st.session_state.get("explore_table") not in names:
        st.session_state.explore_table = names[0]
    top = st.columns([2, 3])
    table = top[0].selectbox("Table", names, key="explore_table")
    info = db.tables[table]
    with top[1]:
        st.markdown(
            '<div style="padding-top:30px">'
            + " ".join([
                chip(f"{info.row_count:,} rows", "cyan"),
                chip(f"{len(info.columns)} columns", "info"),
                chip(f"from {_source_of(table)}", "info"),
                chip(f"loaded {_ago(info.loaded_at)}", "ok"),
            ])
            + "</div>",
            unsafe_allow_html=True,
        )
    st.write("")

    t_cols, t_rows, t_prof = st.tabs(["Columns", "Sample rows", "Column profile"])
    profile = db.profile(table)
    with t_cols:
        view = profile.copy()
        for c in ("min", "max", "mean"):
            view[c] = view[c].map(_cell).astype(str)
        view["mean"] = view["mean"].map(lambda v: f"{float(v):,.2f}" if _is_number(v) else v)
        st.dataframe(
            view, width="stretch", hide_index=True, height=min(560, 38 + 35 * len(view)),
            column_config={
                "column": st.column_config.TextColumn("Column", width="medium"),
                "type": st.column_config.TextColumn("Type"),
                "distinct": st.column_config.NumberColumn("Distinct (approx.)", format="%d"),
                "null_%": st.column_config.ProgressColumn("Nulls", format="%.1f%%", min_value=0, max_value=100),
                "min": "Min", "max": "Max", "mean": "Mean",
            },
        )
    with t_rows:
        n = st.slider("Rows to show", 5, 200, 25, step=5, key=f"rows-{table}")
        st.dataframe(db.preview(table, n), width="stretch", hide_index=True)
    with t_prof:
        cols = [c for c, _ in info.columns]
        default = next((i for i, c in enumerate(cols) if not (c == "id" or c.endswith("_id"))), 0)
        col = st.selectbox("Column", cols, index=default, key=f"prof-col-{table}")
        ctype = dict(info.columns)[col]
        row = profile[profile["column"] == col].iloc[0]
        stats = [
            kpi_card("Type", ctype, "⌗", "", PRIMARY),
            kpi_card("Distinct", f"{int(row['distinct']):,}", "◇", "approximate", ACCENT),
            kpi_card("Nulls", f"{row['null_%']:.1f}%", "∅", "of rows", WARNING if row["null_%"] else SUCCESS),
            kpi_card("Range", f"{_short(_cell(row['min']))} → {_short(_cell(row['max']))}", "↔", "min → max", "#F472B6"),
        ]
        for c, card in zip(st.columns(4), stats):
            c.markdown(card, unsafe_allow_html=True)
        st.write("")
        numeric = ctype in ("DOUBLE", "BIGINT", "INTEGER", "FLOAT", "SMALLINT", "HUGEINT") or ctype.startswith("DECIMAL")
        if numeric:
            fig = px.histogram(db.column_values(table, col), nbins=40)
            fig.update_layout(showlegend=False, xaxis_title=col, yaxis_title="rows")
        elif ctype.startswith(("TIMESTAMP", "DATE")):
            values = db.column_values(table, col)
            fig = px.histogram(values, nbins=40)
            fig.update_layout(showlegend=False, xaxis_title=col, yaxis_title="rows")
        else:
            top_values = db.top_values(table, col)
            fig = px.bar(top_values, x="count", y="value", orientation="h")
            fig.update_yaxes(autorange="reversed", title=None, type="category")
        st.plotly_chart(style_figure(fig, height=360), width="stretch", key=f"prof-{table}-{col}")

    files = st.session_state.file_names
    if files:
        with st.expander(f"Uploaded files ({len(files)})", icon=":material/folder_open:"):
            for fid, fname in files.items():
                tables = st.session_state.file_tables.get(fid, [])
                st.markdown(
                    f'<div class="nlp-row"><div class="nlp-row-main"><div class="nlp-row-title">{esc(fname)}</div></div>'
                    f'<div>{" ".join(chip(t, "cyan") for t in tables) or chip("failed to load", "err")}</div></div>',
                    unsafe_allow_html=True,
                )


def _cell(v) -> str:
    """Tidy SUMMARIZE output: blank for missing, drop midnight times and fractional seconds."""
    s = "" if v is None else str(v)
    if s.lower() in ("nan", "none", "nat", "<na>"):
        return ""
    if len(s) >= 19 and s[4] == "-" and s[10] == " ":
        s = s[:10] if s[11:19] == "00:00:00" else s[:16]
    return s


def _is_number(v) -> bool:
    try:
        float(v)
        return v != ""
    except (TypeError, ValueError):
        return False


def _short(v, n: int = 12) -> str:
    s = str(v)
    if s.endswith(" 00:00:00"):
        s = s[:-9]
    return s if len(s) <= n else s[: n - 1] + "…"


def ai_analyst() -> None:
    page_header("Ask in plain English", "AI Analyst", "Ask a question. Get SQL, results, a chart and insights.")
    db = state.db()
    answers: list[Answer] = st.session_state.answers

    if not db.tables:
        empty_state("✦", "Load data to start asking", "Upload a dataset in the sidebar or load the sample dataset.")
        st.write("")
        st.columns(3)[1].button("Load sample dataset", type="primary", width="stretch", on_click=state.load_sample,
                                icon=":material/dataset:")
        return

    if not answers:
        st.markdown(
            '<div class="nlp-muted" style="margin-bottom:8px">Tables: '
            + " ".join(chip(t, "cyan") for t in db.tables) + "</div>",
            unsafe_allow_html=True,
        )
        st.markdown('<div class="nlp-muted" style="margin:14px 0 6px">Try one of these</div>', unsafe_allow_html=True)
        sugg = _suggestions()
        for i in range(0, len(sugg), 2):
            for col, q in zip(st.columns(2), sugg[i:i + 2]):
                col.button(q, key=f"sugg-{q}", on_click=_ask, args=(q,), width="stretch", icon=":material/bolt:")
    else:
        st.columns([5, 1])[1].button("New chat", icon=":material/add_comment:", width="stretch",
                                     on_click=lambda: st.session_state.update(answers=[]))

    # Conversation, oldest first; the newest answer sits right above the input box.
    for a in answers:
        with st.chat_message("user", avatar="🧑‍💻"):
            st.markdown(f"**{esc(a.question)}**")
        with st.chat_message("assistant", avatar="✨"):
            render_result(a, key=f"chat-{a.uid}-{len(a.attempts)}")

    question = st.chat_input("Ask about your data, e.g. “Share of each pizza type sold as a pie chart”")
    question = question or st.session_state.pop("pending_question", None)
    if question:
        assistant = state.get_assistant()
        if assistant is None:
            st.warning("Add your Groq API key in the sidebar (or set GROQ_API_KEY in .env) to ask questions.", icon="🔑")
            return
        with st.chat_message("user", avatar="🧑‍💻"):
            st.markdown(f"**{esc(question)}**")
        with st.chat_message("assistant", avatar="✨"), st.spinner("Writing SQL, running it and reading the results…"):
            history = [(a.question, a.sql) for a in answers if a.ok]
            answer = ask_pipeline(
                db, assistant, question, history=history,
                row_limit=st.session_state.row_limit, with_insight=st.session_state.with_insight,
            )
        answers.append(answer)
        st.session_state.history.append(answer)
        st.session_state.scroll_to_bottom = True
        st.rerun()

    if st.session_state.pop("scroll_to_bottom", False):
        _run_js(
            """<script>
            try {
              const doc = window.parent.document;
              const msgs = doc.querySelectorAll('[data-testid="stChatMessage"]');
              if (msgs.length) msgs[msgs.length - 2].scrollIntoView({behavior: "smooth", block: "start"});
            } catch (e) {}
            </script>"""
        )


def _run_js(script: str) -> None:
    """Run a small script in an invisible iframe (st.iframe on new Streamlit, components.html on older)."""
    if hasattr(st, "iframe"):
        st.iframe(script, height=1)
    else:
        components.html(script, height=0)


def query_history() -> None:
    page_header("Log", "Query History", "Every question asked this session, with its SQL and results.")
    history: list[Answer] = st.session_state.history
    if not history:
        empty_state("↺", "No queries yet", "Questions you ask in the AI Analyst will show up here.")
        return

    ok = [a for a in history if a.ok]
    cards = [
        kpi_card("Total queries", _fmt_int(len(history)), "✦", "this session", PRIMARY),
        kpi_card("Successful", _fmt_int(len(ok)), "✓", f"{len(ok) / len(history):.0%} success rate", SUCCESS),
        kpi_card("Failed", _fmt_int(len(history) - len(ok)), "✕", "errors or blocked", DANGER),
        kpi_card("Avg. time", f"{sum(a.elapsed_s for a in history) / len(history):.1f}s", "⏱", "question → answer", ACCENT),
    ]
    for col, card in zip(st.columns(4), cards):
        col.markdown(card, unsafe_allow_html=True)
    st.write("")

    f1, f2, f3 = st.columns([3, 1.2, 1])
    search = f1.text_input("Search", placeholder="Search questions or SQL…", label_visibility="collapsed")
    status = f2.selectbox("Status", ["All", "Successful", "Failed"], label_visibility="collapsed")
    f3.button("Clear history", width="stretch", icon=":material/delete_sweep:",
              on_click=lambda: st.session_state.update(history=[]))

    shown = [
        a for a in reversed(history)
        if (not search or search.lower() in a.question.lower() or search.lower() in a.sql.lower())
        and (status == "All" or (status == "Successful") == a.ok)
    ]
    if not shown:
        st.markdown('<div class="nlp-muted">No queries match.</div>', unsafe_allow_html=True)
    for a in shown:
        icon = "✅" if a.ok else "⚠️"
        label = f"{icon}  {a.question}  ·  {a.created_at.strftime('%H:%M:%S')}"
        with st.expander(label):
            meta = [chip(a.created_at.strftime("%d %b %Y, %H:%M:%S"), "info")]
            if a.tables:
                meta += [chip(t, "cyan") for t in a.tables]
            if a.model:
                meta.append(chip(a.model, "info"))
            st.markdown(" ".join(meta), unsafe_allow_html=True)
            st.write("")
            render_result(a, key=f"hist-{a.uid}-{len(a.attempts)}", editable=False)
            if state.db().tables:
                st.button("Ask again", key=f"again-{a.uid}", on_click=_ask, args=(a.question,),
                          icon=":material/replay:")
