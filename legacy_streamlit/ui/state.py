"""Session state, data loading and the Groq assistant, shared by every page."""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from nlpsql.db import Database
from nlpsql.llm import DEFAULT_MODEL, GroqSQLAssistant, LLMError, list_chat_models

SAMPLE_ID = "__sample__"
SAMPLE_PATH = Path(__file__).resolve().parents[1] / "sample_data" / "sales.csv"
PAGES = ["Dashboard", "Data Explorer", "AI Analyst", "Query History"]
PAGE_ICONS = {
    "Dashboard": ":material/dashboard:",
    "Data Explorer": ":material/table_chart:",
    "AI Analyst": ":material/auto_awesome:",
    "Query History": ":material/history:",
}


def init_state() -> None:
    ss = st.session_state
    if "db" not in ss:
        ss.db = Database()
        ss.file_tables = {}  # uploaded file id -> table names it created
        ss.file_names = {}  # uploaded file id -> original file name
        ss.uploader_version = 0
        ss.answers = []  # current AI Analyst conversation, oldest first
        ss.history = []  # every question asked this session, oldest first
    ss.setdefault("nav", PAGES[0])


def db() -> Database:
    return st.session_state.db


def secret(name: str) -> str:
    try:
        return st.secrets.get(name, "") or os.getenv(name, "")
    except Exception:
        return os.getenv(name, "")


def api_key() -> str:
    return st.session_state.get("api_key") or secret("GROQ_API_KEY")


@st.cache_data(ttl=3600, show_spinner=False)
def cached_models(key: str) -> list[str]:
    return list_chat_models(key)


def get_assistant() -> GroqSQLAssistant | None:
    if "assistant_factory" in st.session_state:  # used by tests
        return st.session_state.assistant_factory()
    key = api_key()
    if not key:
        return None
    try:
        return GroqSQLAssistant(api_key=key, model=st.session_state.get("model", DEFAULT_MODEL))
    except LLMError as exc:
        st.error(str(exc))
        return None


def go_to(page: str) -> None:
    """Button callback: switch pages (runs before the nav widget is drawn)."""
    st.session_state.nav = page


def data_changed(reason: str) -> None:
    """A dataset was added, replaced or removed: start a fresh AI Analyst conversation.

    Query History keeps everything, so earlier results can still be looked up.
    """
    if st.session_state.answers:
        st.session_state.answers = []
        st.toast(f"{reason}. The AI Analyst chat was cleared; past queries stay in Query History.", icon="🧹")


def sync_uploads(uploads) -> None:
    """Load new files from the uploader and drop tables for files that were removed."""
    ss = st.session_state
    current = {getattr(up, "file_id", None) or (up.name, up.size): up for up in uploads or []}

    for fid in [f for f in ss.file_tables if f != SAMPLE_ID and f not in current]:
        for name in ss.file_tables.pop(fid):
            db().drop_table(name)
        ss.file_names.pop(fid, None)
        data_changed("A dataset was removed")

    for fid, up in current.items():
        if fid in ss.file_tables:
            continue
        try:
            ss.file_tables[fid] = db().add_file(up.name, up.getvalue())
            ss.file_names[fid] = up.name
            st.toast(f"Loaded {up.name} → {', '.join(ss.file_tables[fid])}", icon="✅")
            data_changed("A dataset was added")
        except Exception as exc:
            ss.file_tables[fid] = []
            ss.file_names[fid] = up.name
            st.error(f"Could not load {up.name}: {exc}")


def load_sample() -> None:
    ss = st.session_state
    if SAMPLE_ID in ss.file_tables:
        return
    ss.file_tables[SAMPLE_ID] = db().add_file("sales.csv", SAMPLE_PATH.read_bytes())
    ss.file_names[SAMPLE_ID] = "sales.csv (sample)"
    data_changed("The sample dataset was added")


def clear_all_data() -> None:
    ss = st.session_state
    for name in list(db().tables):
        db().drop_table(name)
    ss.file_tables, ss.file_names = {}, {}
    ss.uploader_version += 1  # also empties the upload widget
    data_changed("All data was cleared")
