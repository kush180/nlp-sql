"""Streamlit app: upload datasets, ask questions in plain English, get SQL, results, charts and insights."""

from __future__ import annotations

import streamlit as st

from nlpsql.llm import DEFAULT_MODEL, LLMError, pick_default_model
from ui import pages, state
from ui.theme import chip, inject_css

try:  # optional: load a local .env file
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

st.set_page_config(page_title="Ask your data", page_icon="✦", layout="wide", initial_sidebar_state="expanded")
inject_css()
state.init_state()
db = state.db()

# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.markdown(
        '<div class="nlp-brand"><div class="nlp-logo">✦</div><div>'
        '<div class="nlp-brand-name">Ask your data</div>'
        '<div class="nlp-brand-sub">Natural language → SQL</div></div></div>',
        unsafe_allow_html=True,
    )
    with st.container(key="nav"):
        for page in state.PAGES:
            st.button(
                page, key=f"nav-{page}", icon=state.PAGE_ICONS[page], width="stretch",
                type="primary" if st.session_state.nav == page else "secondary",
                on_click=state.go_to, args=(page,),
            )

    st.divider()
    st.markdown('<div class="nlp-section">📂 Data</div>', unsafe_allow_html=True)
    uploads = st.file_uploader(
        "Upload CSV, Excel, Parquet or JSON files",
        type=["csv", "tsv", "txt", "xlsx", "xls", "xlsm", "parquet", "json", "jsonl"],
        accept_multiple_files=True,
        key=f"uploader{st.session_state.uploader_version}",
        label_visibility="collapsed",
    )
    state.sync_uploads(uploads)
    if db.tables:
        st.markdown(
            " ".join(chip(t, "cyan") for t in db.tables)
            + f'<div class="nlp-muted" style="margin-top:6px">{sum(t.row_count for t in db.tables.values()):,} rows loaded</div>',
            unsafe_allow_html=True,
        )
    c1, c2 = st.columns(2)
    if state.SAMPLE_ID not in st.session_state.file_tables:
        c1.button("Sample", width="stretch", on_click=state.load_sample, icon=":material/dataset:")
    if db.tables:
        c2.button("Clear all", width="stretch", on_click=state.clear_all_data, icon=":material/delete:")

    st.divider()
    with st.expander("Settings", icon=":material/settings:", expanded=not state.api_key()):
        if not state.secret("GROQ_API_KEY"):
            st.text_input("Groq API key", type="password", key="api_key", help="Or set GROQ_API_KEY in .env")
        models: list[str] = []
        if state.api_key():
            try:
                models = state.cached_models(state.api_key())
            except LLMError as exc:
                st.caption(f"⚠️ {exc}")
        if models:
            if st.session_state.get("model") not in models:
                st.session_state.model = pick_default_model(models)
            st.selectbox("Groq model", models, key="model", help="Live list of models your Groq key can use")
        else:
            st.text_input("Groq model", value=DEFAULT_MODEL, key="model")
        st.number_input("Max rows returned", min_value=10, max_value=100_000, value=1000, step=100, key="row_limit")
        st.toggle("Generate text insights", value=True, key="with_insight")
    status = chip("Groq connected", "ok") if state.api_key() else chip("Add a Groq API key", "err")
    st.markdown(status, unsafe_allow_html=True)

# Widgets inside a closed expander still register their defaults, but make sure they exist.
st.session_state.setdefault("row_limit", 1000)
st.session_state.setdefault("with_insight", True)

# ------------------------------------------------------------------- page
{
    "Dashboard": pages.dashboard,
    "Data Explorer": pages.data_explorer,
    "AI Analyst": pages.ai_analyst,
    "Query History": pages.query_history,
}[st.session_state.nav]()
