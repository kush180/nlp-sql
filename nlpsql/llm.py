"""Groq-backed text-to-SQL generation, SQL repair and result insights."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

import pandas as pd

# Groq retires models regularly, so the app lists live models from the API and
# picks the first of these that the account can use.
PREFERRED_MODELS = [
    "openai/gpt-oss-120b",
    "qwen/qwen3.6-27b",
    "openai/gpt-oss-20b",
    "llama-3.1-8b-instant",
]
DEFAULT_MODEL = os.getenv("GROQ_MODEL") or PREFERRED_MODELS[0]

# Model ids that are not chat/text models (speech, TTS, safety classifiers).
_NON_CHAT = ("whisper", "tts", "playai", "guard", "prompt-guard", "safeguard", "orpheus", "distil")

SQL_SYSTEM_PROMPT = """You are an expert data analyst who writes DuckDB SQL.
You are given the schema of the user's tables (with a few sample rows) and a question.
Write ONE read-only DuckDB SELECT query (CTEs with WITH are fine) that answers the question.

Rules:
- Use only the tables and columns listed in the schema. Quote identifiers with double quotes if needed.
- Never modify data: no INSERT, UPDATE, DELETE, CREATE, DROP, ALTER, COPY, ATTACH, PRAGMA or SET.
- Do not read files or URLs (no read_csv, read_parquet, etc.).
- Prefer readable column aliases (e.g. total_revenue) and ORDER BY for ranked results.
- Add a LIMIT (e.g. 100) when the question does not ask for every row.
- Use DuckDB functions for dates (date_trunc, strftime, extract) and string matching (ILIKE).
- If the question cannot be answered from the data, set "sql" to "" and explain why.

Also choose a chart for the result:
- If the user asks for a specific chart (pie, donut, bar, horizontal bar, line, area, scatter, histogram),
  you MUST use that type, and shape the query to fit it.
- pie/donut: return exactly one label column (x) and one numeric column (y). If percentages are asked
  for, compute them, e.g. ROUND(100.0 * SUM(x) / SUM(SUM(x)) OVER (), 2) AS pct.
- line/area: x is a date or ordered column. bar: x is a category. scatter: two numeric columns.
- Otherwise pick the chart that best fits the answer, or "none" for a single value or a plain list.
- x, y and color must be column names (aliases) of YOUR query's result. color is optional.

Reply with a JSON object only, of the form:
{"sql": "<the query>", "explanation": "<one short sentence on what the query does>",
 "chart": {"type": "<pie|donut|bar|hbar|line|area|scatter|histogram|none>", "x": "<column>", "y": "<column>", "color": "<column or null>"}}"""

FIX_PROMPT = """The previous query failed in DuckDB.

Query:
{sql}

Error:
{error}

Return a corrected query in the same JSON format."""

INSIGHT_SYSTEM_PROMPT = """You are a concise data analyst. You are given a user's question, the SQL that
was run, and the result (summary statistics and the first rows).
Write 2-4 short bullet points of insight about the result in plain English: the direct answer,
notable highs/lows, trends or concentration, and anything surprising.
Only state facts supported by the data shown. Use numbers from the result. Do not mention SQL.
If the result is empty, say so and suggest why briefly."""


class LLMError(RuntimeError):
    pass


@dataclass
class SQLGeneration:
    sql: str
    explanation: str
    chart: dict | None = None


def _get_client(api_key: str | None):
    from groq import Groq

    key = api_key or os.getenv("GROQ_API_KEY")
    if not key:
        raise LLMError("No Groq API key set. Add GROQ_API_KEY to your environment or the sidebar.")
    return Groq(api_key=key)


def list_chat_models(api_key: str | None = None, client=None) -> list[str]:
    """Return the chat model ids available to this Groq key, preferred ones first."""
    client = client or _get_client(api_key)
    if hasattr(client, "with_options"):
        client = client.with_options(timeout=10, max_retries=1)
    try:
        models = client.models.list().data
    except Exception as exc:
        raise LLMError(f"Could not list Groq models: {exc}") from exc
    ids = sorted(
        m.id
        for m in models
        if getattr(m, "active", True) and not any(k in m.id.lower() for k in _NON_CHAT)
    )
    preferred = [m for m in PREFERRED_MODELS if m in ids]
    return preferred + [m for m in ids if m not in preferred]


def pick_default_model(available: list[str]) -> str:
    """Use GROQ_MODEL if it is available, else the first preferred/available model."""
    env = os.getenv("GROQ_MODEL")
    if env and env in available:
        return env
    return available[0] if available else DEFAULT_MODEL


def _parse_generation(text: str) -> SQLGeneration:
    text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        data = None
        if match:
            try:
                data = json.loads(match.group(0))
            except json.JSONDecodeError:
                data = None
        if data is None:
            fence = re.search(r"```(?:sql)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
            return SQLGeneration(sql=(fence.group(1) if fence else text).strip(), explanation="")
    chart = data.get("chart") if isinstance(data.get("chart"), dict) else None
    return SQLGeneration(
        sql=str(data.get("sql", "")).strip(),
        explanation=str(data.get("explanation", "")).strip(),
        chart=chart,
    )


class GroqSQLAssistant:
    def __init__(self, api_key: str | None = None, model: str = DEFAULT_MODEL, client=None) -> None:
        self.model = model
        self._client = client or _get_client(api_key)

    def _chat(self, messages: list[dict], json_mode: bool, temperature: float = 0.0) -> str:
        kwargs = dict(model=self.model, messages=messages, temperature=temperature)
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        try:
            resp = self._client.chat.completions.create(**kwargs)
        except Exception as exc:  # groq raises several error types; surface them uniformly
            if json_mode and ("response_format" in str(exc) or "json" in str(exc).lower()):
                # Some models do not support JSON mode; the prompt still asks for JSON.
                kwargs.pop("response_format", None)
                try:
                    resp = self._client.chat.completions.create(**kwargs)
                except Exception as exc2:
                    raise LLMError(f"Groq API call failed: {exc2}") from exc2
            elif "model_not_found" in str(exc) or "decommissioned" in str(exc):
                raise LLMError(
                    f"The Groq model '{self.model}' is not available to your key. "
                    "Pick another model in the sidebar."
                ) from exc
            else:
                raise LLMError(f"Groq API call failed: {exc}") from exc
        return resp.choices[0].message.content or ""

    @staticmethod
    def _sql_messages(schema: str, question: str, history: list[tuple[str, str]] | None) -> list[dict]:
        messages = [
            {"role": "system", "content": SQL_SYSTEM_PROMPT},
            {"role": "user", "content": f"SCHEMA:\n{schema}"},
        ]
        # A few previous turns let the user ask follow-ups like "now only for 2024".
        for prev_q, prev_sql in (history or [])[-3:]:
            messages.append({"role": "user", "content": f"QUESTION: {prev_q}"})
            messages.append({"role": "assistant", "content": json.dumps({"sql": prev_sql, "explanation": ""})})
        messages.append({"role": "user", "content": f"QUESTION: {question}"})
        return messages

    def generate_sql(self, schema: str, question: str, history: list[tuple[str, str]] | None = None) -> SQLGeneration:
        messages = self._sql_messages(schema, question, history)
        return _parse_generation(self._chat(messages, json_mode=True))

    def fix_sql(self, schema: str, question: str, sql: str, error: str) -> SQLGeneration:
        messages = self._sql_messages(schema, question, None)
        messages.append({"role": "assistant", "content": json.dumps({"sql": sql, "explanation": ""})})
        messages.append({"role": "user", "content": FIX_PROMPT.format(sql=sql, error=error)})
        return _parse_generation(self._chat(messages, json_mode=True))

    def insights(self, question: str, sql: str, df: pd.DataFrame, truncated: bool = False) -> str:
        messages = [
            {"role": "system", "content": INSIGHT_SYSTEM_PROMPT},
            {"role": "user", "content": build_insight_context(question, sql, df, truncated)},
        ]
        return self._chat(messages, json_mode=False, temperature=0.2).strip()


def build_insight_context(question: str, sql: str, df: pd.DataFrame, truncated: bool, max_rows: int = 30) -> str:
    parts = [f"QUESTION: {question}", f"SQL:\n{sql}", f"ROWS RETURNED: {len(df)}{' (truncated)' if truncated else ''}"]
    if not df.empty:
        numeric = df.select_dtypes("number")
        if not numeric.empty and len(df) > 1:
            parts.append("NUMERIC SUMMARY:\n" + numeric.describe().round(3).to_csv())
        parts.append(f"FIRST {min(max_rows, len(df))} ROWS (CSV):\n" + df.head(max_rows).to_csv(index=False))
    return "\n\n".join(parts)
