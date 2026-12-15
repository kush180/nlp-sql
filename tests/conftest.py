from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from nlpsql.db import Database
from nlpsql.llm import GroqSQLAssistant

ROOT = Path(__file__).resolve().parents[1]


class FakeGroqClient:
    """Mimics groq.Groq().chat.completions.create with scripted replies."""

    def __init__(self, replies: list[str]):
        self.replies = list(replies)
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        content = self.replies.pop(0) if self.replies else "- No more scripted replies."
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def sql_reply(sql: str, explanation: str = "test") -> str:
    return json.dumps({"sql": sql, "explanation": explanation})


@pytest.fixture
def sales_db() -> Database:
    db = Database()
    db.add_file("sales.csv", (ROOT / "sample_data" / "sales.csv").read_bytes())
    return db


@pytest.fixture
def make_assistant():
    def _make(replies: list[str]):
        client = FakeGroqClient(replies)
        return GroqSQLAssistant(client=client, model="test-model"), client

    return _make
