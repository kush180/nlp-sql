"""End-to-end flow: question -> SQL -> results -> insight."""

from __future__ import annotations

import time
import uuid
from datetime import datetime
from dataclasses import dataclass, field

import pandas as pd

from .db import Database, QueryResult
from .llm import GroqSQLAssistant, LLMError
from .safety import UnsafeQueryError
from .viz import ChartSpec, resolve_chart


@dataclass
class Answer:
    question: str
    sql: str = ""
    explanation: str = ""
    df: pd.DataFrame | None = None
    truncated: bool = False
    insight: str = ""
    error: str = ""
    attempts: list[str] = field(default_factory=list)
    llm_chart: dict | None = None
    chart: ChartSpec | None = None
    uid: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    created_at: datetime = field(default_factory=datetime.now)
    elapsed_s: float = 0.0
    tables: list[str] = field(default_factory=list)  # tables loaded when the question was asked
    model: str = ""

    @property
    def ok(self) -> bool:
        return self.df is not None and not self.error


def run_sql(db: Database, answer: Answer, sql: str, row_limit: int) -> QueryResult:
    result = db.run_query(sql, row_limit=row_limit)
    answer.sql, answer.df, answer.truncated = result.sql, result.df, result.truncated
    answer.chart = resolve_chart(result.df, answer.question, answer.llm_chart)
    return result


def ask(
    db: Database,
    assistant: GroqSQLAssistant,
    question: str,
    history: list[tuple[str, str]] | None = None,
    row_limit: int = 1000,
    max_fixes: int = 1,
    with_insight: bool = True,
) -> Answer:
    started = time.perf_counter()
    answer = _ask(db, assistant, question, history, row_limit, max_fixes, with_insight)
    answer.elapsed_s = time.perf_counter() - started
    answer.tables = list(db.tables)
    answer.model = getattr(assistant, "model", "")
    return answer


def _ask(db, assistant, question, history, row_limit, max_fixes, with_insight) -> Answer:
    answer = Answer(question=question)
    schema = db.schema_prompt()
    try:
        gen = assistant.generate_sql(schema, question, history)
    except LLMError as exc:
        answer.error = str(exc)
        return answer

    answer.sql, answer.explanation, answer.llm_chart = gen.sql, gen.explanation, gen.chart
    if not gen.sql:
        answer.error = gen.explanation or "The model could not write a query for this question."
        return answer

    sql = gen.sql
    for attempt in range(max_fixes + 1):
        answer.attempts.append(sql)
        try:
            run_sql(db, answer, sql, row_limit)
            answer.error = ""
            break
        except UnsafeQueryError as exc:
            # Never retry around the safety check.
            answer.error = f"Blocked: {exc}"
            return answer
        except Exception as exc:  # DuckDB errors: let the model try to fix them
            answer.error = str(exc)
            if attempt == max_fixes:
                return answer
            try:
                fixed = assistant.fix_sql(schema, question, sql, str(exc))
            except LLMError as llm_exc:
                answer.error = f"{exc}\n\nRepair failed: {llm_exc}"
                return answer
            if not fixed.sql:
                return answer
            sql = fixed.sql
            answer.explanation = fixed.explanation or answer.explanation
            answer.llm_chart = fixed.chart or answer.llm_chart

    if with_insight and answer.df is not None:
        answer.insight = generate_insight(assistant, answer)
    return answer


def generate_insight(assistant: GroqSQLAssistant, answer: Answer) -> str:
    try:
        return assistant.insights(answer.question, answer.sql, answer.df, answer.truncated)
    except LLMError as exc:
        return f"_Could not generate insights: {exc}_"
