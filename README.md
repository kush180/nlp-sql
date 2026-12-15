# Ask your data (natural language → SQL)

Upload datasets, ask questions in plain English, and get the SQL, results, a chart and short insights.

- **Frontend:** React (Vite), dark analytics UI, in `frontend/`
- **Backend:** Python FastAPI (`server.py`), DuckDB in memory, Groq for question → SQL and insights

| Section | What it shows |
| --- | --- |
| **Dashboard** | Dataset, table, row and query counts, the loaded tables, and recent queries |
| **Data Explorer** | Each table's columns, types, null %, distinct values, min/max/mean, sample rows, and a per-column profile chart |
| **AI Analyst** | Chat: ask a question, get insights, a chart, the result table and the SQL (editable) |
| **Query History** | Every question this session with its SQL and results; search, filter by status, ask again |

## Screenshots

**Dashboard**

![Dashboard](docs/screenshots/dashboard.png)

**Data Explorer**

![Data Explorer](docs/screenshots/data-explorer.png)

**AI Analyst**

![AI Analyst](docs/screenshots/ai-analyst.png)

**Query History**

![Query History](docs/screenshots/query-history.png)

## Run it

You only need Python. The React app is already built into `frontend/dist`, and the Python server serves it.

```bash
python -m venv .venv
.venv\Scripts\activate             # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env             # macOS/Linux: cp .env.example .env   (then add your GROQ_API_KEY)
python server.py                   # opens http://localhost:8000
```

Next time, just double-click `start.bat` (Windows) or run `./start.sh`.
Get a Groq API key at <https://console.groq.com/keys>; you can also paste it under **Settings** in the app.

## Changing the frontend

Only needed if you edit files in `frontend/src`. Requires Node.js 20+.

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173 with hot reload; keep `python server.py` running for the API
npm run build      # rebuilds frontend/dist, which server.py serves
```

## Asking questions

- "Total revenue by category"
- "Monthly revenue trend in 2025"
- "Share of each product sold, in percentages, as a pie chart"
- "Now only for Electronics" (follow-ups use the earlier questions in the chat)

Name a chart to get it (pie, donut, bar, horizontal bar, line, area, scatter, histogram), or let the app pick one. You can switch the chart type and columns above each chart. New answers appear at the bottom. Adding or removing a dataset starts a fresh chat; earlier questions stay in Query History.

## Supported files

CSV / TSV (delimiter auto-detected), Excel (`.xlsx`, `.xls`; every sheet becomes its own table), Parquet, JSON / JSON Lines.
Each file becomes a table named after the file. Column names are cleaned to `snake_case`, and date-like text columns are converted to dates.

## How it works

1. `nlpsql/db.py` loads uploads into an in-memory DuckDB database and describes the schema (columns, types, 3 sample rows per table).
2. `nlpsql/llm.py` sends the schema and question to Groq and gets back JSON with the SQL and a chart suggestion.
3. `nlpsql/safety.py` checks the SQL, then it runs with a row limit and a timeout. On a DuckDB error the model gets one repair attempt.
4. `nlpsql/viz.py` picks the chart (a chart named in the question always wins) and builds it with Plotly; the React app draws it.
5. The model writes 2–4 bullet insights from a summary of the result.

## Safety

- Only a single `SELECT` / `WITH … SELECT` statement can run (DuckDB's parser plus a keyword blocklist). Anything else is blocked and never retried.
- DuckDB's file and network access is disabled and locked, so queries can't read files from disk or URLs.
- Results are capped (default 1,000 rows) and queries stop after 30 s.
- Only the schema, 3 sample rows per table and a result summary are sent to Groq, never the full dataset.
- The server listens on `127.0.0.1` only. It keeps data in memory for one local user; it is not meant to be exposed on a network.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `GROQ_API_KEY` | – | Groq API key (or enter it under Settings) |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Default model; Settings lists the live models your key can use |
| `PORT` | `8000` | Server port |
| `OPEN_BROWSER` | `1` | Set to `0` to stop `server.py` opening a browser tab |

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests use a fake Groq client, so no API key or network is needed.

## Accuracy

`evals/` measures how often the app turns a question into the right answer. It runs 48 questions
(aggregates, filters, grouping, rankings, dates, percentages and window functions, a join, chat
follow-ups, and two questions the data cannot answer) through the app's own pipeline with Groq, and
compares each result with the result of a hand-written gold query (execution accuracy).

```bash
python -m evals.run_eval            # needs GROQ_API_KEY; writes evals/REPORT.md and evals/results/*.json
python -m evals.run_eval --runs 3   # repeat the set to see run-to-run variation
python -m evals.run_eval --gold     # check the harness itself: gold SQL as the model, no API calls
```

Latest results, with every failure and its SQL, are in [evals/REPORT.md](evals/REPORT.md).

## Troubleshooting

- **`model_not_found` from Groq:** pick another model under Settings; the list comes live from your key.
- **"Frontend not built" at localhost:8000:** `frontend/dist` is missing; run the build steps above.
- **Port 8000 in use:** `set PORT=8001` (macOS/Linux: `PORT=8001 python server.py`).
