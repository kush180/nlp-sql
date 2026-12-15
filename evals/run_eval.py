"""Measure the execution accuracy of the app's question -> SQL pipeline.

Each question in evals/questions.json goes through the same code path as the app
(nlpsql.pipeline.ask: schema prompt -> Groq -> safety check -> DuckDB, with one
repair attempt on a DuckDB error). The result is compared with the result of
the gold SQL (see evals/compare.py). Insights are skipped, since they do not
change the SQL.

Usage (from the repo root, with GROQ_API_KEY in .env or the environment):

    python -m evals.run_eval                     # default model, 1 run
    python -m evals.run_eval --model openai/gpt-oss-20b --runs 3
    python -m evals.run_eval --only q23 q24      # a few questions
    python -m evals.run_eval --gold              # check the harness: gold SQL as the "model", no API calls

Writes evals/results/<timestamp>_<model>.json and evals/REPORT.md.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402

from evals.compare import results_match  # noqa: E402
from nlpsql.db import Database  # noqa: E402
from nlpsql.llm import DEFAULT_MODEL, GroqSQLAssistant, LLMError, SQLGeneration, list_chat_models  # noqa: E402
from nlpsql.pipeline import ask  # noqa: E402

QUESTIONS = ROOT / "evals" / "questions.json"
RESULTS_DIR = ROOT / "evals" / "results"
REPORT = ROOT / "evals" / "REPORT.md"

# Equivalent ways to write a date key; a gold query with {month} etc. is expanded
# into one acceptable variant per entry.
KEY_VARIANTS = {
    "month": [
        "date_trunc('month', order_date)",
        "month(order_date)",
        "monthname(order_date)",
        "strftime(order_date, '%b')",
    ],
    "quarter": [
        "quarter(order_date)",
        "date_trunc('quarter', order_date)",
        "'Q' || quarter(order_date)",
    ],
    "dow": ["dayname(order_date)", "strftime(order_date, '%a')"],
}


def expand_gold(sqls: list[str]) -> list[str]:
    out = []
    for sql in sqls:
        keys = [k for k in KEY_VARIANTS if "{" + k + "}" in sql]
        if not keys:
            out.append(sql)
            continue
        key = keys[0]  # one placeholder per query is enough for this set
        out.extend(expand_gold([sql.replace("{" + key + "}", v) for v in KEY_VARIANTS[key]]))
    return out


def load_questions() -> dict:
    return json.loads(QUESTIONS.read_text(encoding="utf-8"))


def build_db(spec: dict) -> Database:
    db = Database()
    for rel in spec["datasets"]:
        path = ROOT / rel
        db.add_file(path.name, path.read_bytes())
    return db


class GoldAssistant:
    """Stands in for Groq and answers with the first gold query; checks the harness itself."""

    model = "gold-sql"

    def __init__(self, questions: list[dict]):
        self.by_question = {q["question"]: (expand_gold(q["gold"]) or [""])[0] for q in questions}

    def generate_sql(self, schema, question, history=None):
        sql = self.by_question[question]
        return SQLGeneration(sql=sql, explanation="" if sql else "The data has no such column.")

    def fix_sql(self, schema, question, sql, error):
        return SQLGeneration(sql="", explanation="")


_RATE_LIMIT = re.compile(r"429|rate.?limit", re.IGNORECASE)
_RETRY_IN = re.compile(r"try again in (?:(\d+)m)?([\d.]+)s", re.IGNORECASE)


class DailyLimit(RuntimeError):
    pass


def ask_with_backoff(db, assistant, question, history, max_tries=6):
    """Run the app pipeline; wait and retry when Groq rate-limits (that is not a model error)."""
    for attempt in range(max_tries):
        answer = ask(db, assistant, question, history=history, with_insight=False)
        if not (answer.error and _RATE_LIMIT.search(answer.error)) or attempt == max_tries - 1:
            return answer
        m = _RETRY_IN.search(answer.error)
        wait = (int(m.group(1) or 0) * 60 + float(m.group(2)) + 1) if m else 15 * (attempt + 1)
        if wait > 600:
            raise DailyLimit(f"Groq says to wait {wait / 60:.0f} minutes (daily token limit?)")
        print(f"    rate limited, waiting {wait:.0f}s", flush=True)
        time.sleep(wait)
    return answer


def gold_results(db: Database, q: dict):
    return [db.run_query(sql, row_limit=100_000).df for sql in expand_gold(q["gold"])]


def score(q: dict, answer, golds) -> dict:
    """Classify one answer. Returns status, strict and relaxed correctness."""
    rec = {
        "id": q["id"], "category": q["category"], "question": q["question"],
        "gold_sql": q["gold"], "pred_sql": answer.sql, "attempts": len(answer.attempts),
        "error": answer.error, "elapsed_s": round(answer.elapsed_s, 2),
    }
    if q.get("expect_no_sql"):
        declined = not answer.attempts  # the model returned no SQL, so nothing ran
        rec.update(status="declined" if declined else "answered_unanswerable",
                   strict=declined, relaxed=declined)
        return rec
    if not answer.attempts:
        rec.update(status="llm_error" if _RATE_LIMIT.search(answer.error or "") else "no_sql",
                   strict=False, relaxed=False)
        return rec
    if answer.error:
        rec.update(status="blocked" if answer.error.startswith("Blocked") else "sql_error",
                   strict=False, relaxed=False)
        return rec
    ordered = bool(q.get("ordered"))
    strict = any(results_match(g, answer.df, ordered=ordered, strict=True) for g in golds)
    relaxed = strict or any(results_match(g, answer.df, ordered=ordered, strict=False) for g in golds)
    rec.update(status="correct" if relaxed else "wrong_result", strict=strict, relaxed=relaxed,
               pred_preview=answer.df.head(5).astype(str).values.tolist(),
               pred_columns=list(answer.df.columns), pred_rows=len(answer.df),
               gold_preview=golds[0].head(5).astype(str).values.tolist(), gold_rows=len(golds[0]))
    return rec


def run_once(db, assistant, questions, delay: float) -> list[dict]:
    records = []
    for i, q in enumerate(questions, 1):
        golds = gold_results(db, q) if q["gold"] else []
        history = [tuple(h) for h in q.get("history", [])] or None
        try:
            answer = ask_with_backoff(db, assistant, q["question"], history)
        except DailyLimit as exc:
            print(f"  {exc}. Stopping this run after {len(records)} questions; saving what ran.", flush=True)
            break
        rec = score(q, answer, golds)
        records.append(rec)
        mark = "ok " if rec["relaxed"] else "XX "
        print(f"  [{i:2}/{len(questions)}] {mark}{q['id']} {rec['status']:<22} {q['question'][:60]}", flush=True)
        if not rec["relaxed"] and rec["error"]:
            print(f"      {rec['error'].strip().splitlines()[0][:200]}", flush=True)
        if delay and i < len(questions):
            time.sleep(delay)
    return records


def summarize(records: list[dict]) -> dict:
    n = len(records)
    by_cat = defaultdict(lambda: [0, 0, 0])
    for r in records:
        c = by_cat[r["category"]]
        c[0] += 1
        c[1] += r["strict"]
        c[2] += r["relaxed"]
    statuses = defaultdict(int)
    for r in records:
        statuses[r["status"]] += 1
    lat = [r["elapsed_s"] for r in records]
    return {
        "n": n,
        "strict": sum(r["strict"] for r in records),
        "relaxed": sum(r["relaxed"] for r in records),
        "by_category": {k: {"n": v[0], "strict": v[1], "relaxed": v[2]} for k, v in by_cat.items()},
        "statuses": dict(statuses),
        "repaired": sum(1 for r in records if r["attempts"] > 1 and r["relaxed"]),
        "median_latency_s": round(statistics.median(lat), 2) if lat else 0,
    }


def git_info() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        return sha + (" (uncommitted changes)" if dirty else "")
    except OSError:
        return "unknown"


def pct(a: int, n: int) -> str:
    return f"{100 * a / n:.1f}%" if n else "n/a"


def write_report(meta: dict, runs: list[list[dict]]) -> str:
    sums = [summarize(r) for r in runs]
    n = sums[0]["n"]
    lines = [
        "# Text-to-SQL accuracy report", "",
        f"- **Model:** `{meta['model']}` (Groq), temperature 0",
        f"- **Date:** {meta['date']}",
        f"- **Code:** commit {meta['git']}; Python {meta['python']}, DuckDB {meta['duckdb']}",
        f"- **Questions:** {n} ([evals/questions.json](questions.json)), on `sales` (600 rows) and `region_targets` (4 rows)",
        "- **Pipeline:** the app's own `nlpsql.pipeline.ask` (schema prompt, Groq, safety check, DuckDB, one repair attempt on an error)",
        "- **Metric:** execution accuracy: a question counts as correct when the query's result matches the gold query's result "
        "(rules in [evals/compare.py](compare.py)). *Strict* needs exactly the gold columns; *relaxed* lets the answer include extra columns.",
        "",
        "## Result", "",
    ]
    if len(runs) == 1:
        s = sums[0]
        lines += [
            f"| | Correct | Accuracy |", "|---|---|---|",
            f"| Relaxed (headline) | {s['relaxed']}/{n} | **{pct(s['relaxed'], n)}** |",
            f"| Strict | {s['strict']}/{n} | {pct(s['strict'], n)} |", "",
            f"Median time per question: {s['median_latency_s']}s. Questions fixed by the repair step: {s['repaired']}.", "",
        ]
    else:
        rel = [100 * s["relaxed"] / n for s in sums]
        st = [100 * s["strict"] / n for s in sums]
        lines += [
            f"{len(runs)} runs of the full set.", "",
            "| Run | Relaxed | Strict |", "|---|---|---|",
            *[f"| {i} | {s['relaxed']}/{n} ({pct(s['relaxed'], n)}) | {s['strict']}/{n} ({pct(s['strict'], n)}) |" for i, s in enumerate(sums, 1)],
            f"| **Mean** | **{statistics.mean(rel):.1f}%** (min {min(rel):.1f}, max {max(rel):.1f}) | {statistics.mean(st):.1f}% |", "",
        ]
    lines += ["## By category" + (" (run 1)" if len(runs) > 1 else ""), "",
              "| Category | Questions | Relaxed | Strict |", "|---|---|---|---|"]
    for cat, c in sums[0]["by_category"].items():
        lines.append(f"| {cat} | {c['n']} | {c['relaxed']} ({pct(c['relaxed'], c['n'])}) | {c['strict']} ({pct(c['strict'], c['n'])}) |")
    lines += ["", "Outcomes: " + ", ".join(f"{k} {v}" for k, v in sorted(sums[0]["statuses"].items())), ""]

    failures = [r for r in runs[0] if not r["relaxed"]]
    lines += ["## Failures" + (" (run 1)" if len(runs) > 1 else ""), ""]
    if not failures:
        lines.append("None.")
    for r in failures:
        lines += [f"### {r['id']} ({r['category']}): {r['question']}", "", f"Outcome: **{r['status']}**", ""]
        if r["gold_sql"]:
            lines += ["Gold:", "```sql", r["gold_sql"][0], "```"]
        if r["pred_sql"]:
            lines += ["Model:", "```sql", r["pred_sql"], "```"]
        if r.get("error"):
            lines += [f"Error: `{r['error'].strip().splitlines()[0][:300]}`"]
        if "pred_preview" in r:
            lines += [f"Model returned {r['pred_rows']} rows, columns {r['pred_columns']}; first rows {r['pred_preview'][:3]}. "
                      f"Gold has {r['gold_rows']} rows; first rows {r['gold_preview'][:3]}."]
        lines.append("")
    near = [r for r in runs[0] if r["relaxed"] and not r["strict"]]
    if near:
        lines += ["## Correct only in relaxed mode (extra columns)", "",
                  *[f"- {r['id']}: {r['question']} (columns {r.get('pred_columns')})" for r in near], ""]
    lines += ["## Reproduce", "", "```", f"python -m evals.run_eval --model {meta['model']}" + (f" --runs {len(runs)}" if len(runs) > 1 else ""), "```", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", default=None, help=f"Groq model id (default: GROQ_MODEL or {DEFAULT_MODEL})")
    p.add_argument("--runs", type=int, default=1, help="run the whole set this many times")
    p.add_argument("--only", nargs="*", help="question ids to run")
    p.add_argument("--delay", type=float, default=1.0, help="seconds between questions (Groq rate limits)")
    p.add_argument("--gold", action="store_true", help="use the gold SQL as the model (no API calls)")
    p.add_argument("--no-report", action="store_true", help="do not overwrite evals/REPORT.md")
    args = p.parse_args(argv)

    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass

    spec = load_questions()
    questions = [q for q in spec["questions"] if not args.only or q["id"] in args.only]
    db = build_db(spec)

    if args.gold:
        assistant = GoldAssistant(spec["questions"])
        model = assistant.model
    else:
        if not os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API_KEY") == "your_groq_api_key_here":
            print("GROQ_API_KEY is not set. Add it to .env (see .env.example).", file=sys.stderr)
            return 2
        model = args.model or os.getenv("GROQ_MODEL") or DEFAULT_MODEL
        try:
            available = list_chat_models()
        except LLMError as exc:
            print(exc, file=sys.stderr)
            return 2
        if model not in available:
            print(f"Model '{model}' is not available to this key. Available: {', '.join(available)}", file=sys.stderr)
            return 2
        assistant = GroqSQLAssistant(model=model)

    print(f"Evaluating {len(questions)} questions with {model}, {args.runs} run(s)")
    runs = []
    for k in range(args.runs):
        if args.runs > 1:
            print(f"Run {k + 1}/{args.runs}")
        records = run_once(db, assistant, questions, 0 if args.gold else args.delay)
        if records:
            runs.append(records)
        if len(records) < len(questions):
            break
    if not runs:
        print("Nothing ran.", file=sys.stderr)
        return 1
    complete = all(len(r) == len(questions) for r in runs)

    meta = {
        "model": model,
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "git": git_info(),
        "python": platform.python_version(),
        "duckdb": duckdb.__version__,
        "questions": len(questions),
        "runs": args.runs,
    }
    for i, s in enumerate(summarize(r) for r in runs):
        print(f"Run {i + 1}: relaxed {s['relaxed']}/{s['n']} ({pct(s['relaxed'], s['n'])}), strict {s['strict']}/{s['n']} ({pct(s['strict'], s['n'])})")

    if args.gold:
        return 0 if all(r["relaxed"] for run in runs for r in run) else 1
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = RESULTS_DIR / f"{stamp}_{re.sub(r'[^A-Za-z0-9.-]+', '-', model)}.json"
    out.write_text(json.dumps({"meta": meta, "summary": [summarize(r) for r in runs], "runs": runs}, indent=2, default=str), encoding="utf-8")
    print(f"Saved {out.relative_to(ROOT)}")
    if not complete:
        print("A run stopped early, so evals/REPORT.md was not updated.")
    elif not args.no_report and not args.only:
        REPORT.write_text(write_report(meta, runs), encoding="utf-8")
        print(f"Wrote {REPORT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
