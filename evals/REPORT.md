# Text-to-SQL accuracy report

- **Model:** `openai/gpt-oss-120b` (Groq), temperature 0
- **Date:** 2026-12-15 17:52 UTC
- **Code:** commit d13ff79 (uncommitted changes); Python 3.12.0, DuckDB 2.0.1
- **Questions:** 48 ([evals/questions.json](questions.json)), on `sales` (600 rows) and `region_targets` (4 rows)
- **Pipeline:** the app's own `nlpsql.pipeline.ask` (schema prompt, Groq, safety check, DuckDB, one repair attempt on an error)
- **Metric:** execution accuracy: a question counts as correct when the query's result matches the gold query's result (rules in [evals/compare.py](compare.py)). *Strict* needs exactly the gold columns; *relaxed* lets the answer include extra columns.

## Result

| | Correct | Accuracy |
|---|---|---|
| Relaxed (headline) | 48/48 | **100.0%** |
| Strict | 33/48 | 68.8% |

Median time per question: 7.08s. Questions fixed by the repair step: 0.

## By category

| Category | Questions | Relaxed | Strict |
|---|---|---|---|
| aggregate | 6 | 6 (100.0%) | 6 (100.0%) |
| filter | 4 | 4 (100.0%) | 4 (100.0%) |
| group_by | 6 | 6 (100.0%) | 6 (100.0%) |
| ranking | 6 | 6 (100.0%) | 2 (33.3%) |
| date | 8 | 8 (100.0%) | 4 (50.0%) |
| multi_filter | 5 | 5 (100.0%) | 4 (80.0%) |
| percent_window | 4 | 4 (100.0%) | 1 (25.0%) |
| join | 4 | 4 (100.0%) | 2 (50.0%) |
| follow_up | 3 | 3 (100.0%) | 2 (66.7%) |
| unanswerable | 2 | 2 (100.0%) | 2 (100.0%) |

Outcomes: correct 46, declined 2

## Failures

None.
## Correct only in relaxed mode (extra columns)

- q17: Which product generated the most revenue? (columns ['x', 'y'])
- q19: Which region had the fewest orders? (columns ['region', 'order_count'])
- q21: Rank the regions by total revenue, highest first (columns ['region', 'total_revenue', 'revenue_rank'])
- q22: Which category has the lowest average revenue per order? (columns ['x', 'y'])
- q24: Which month had the highest revenue? (columns ['month', 'total_revenue'])
- q28: Which day of the week has the most orders? (columns ['day_of_week', 'order_count'])
- q29: Which region had the highest revenue in the second half of 2025 (July to December)? (columns ['region', 'total_revenue'])
- q30: Show the cumulative (running total) revenue by month for 2025 (columns ['month', 'monthly_revenue', 'cumulative_revenue'])
- q35: Which products have an average unit price above 300? (columns ['x', 'y'])
- q36: What percentage of total revenue comes from Electronics? (columns ['category', 'pct'])
- q38: For each region, which product sold the most units? (columns ['region', 'product', 'units'])
- q39: Which products have total revenue above the average total revenue per product? (columns ['product', 'total_revenue'])
- q40: Which regions beat their revenue target? (columns ['region', 'total_revenue', 'revenue_target'])
- q42: Who manages the region with the highest total revenue? (columns ['manager', 'region', 'total_revenue'])
- q46: And how many of those were Electronics? (columns ['west_order_count', 'west_electronics_order_count'])

## Repeat runs

The full set was run a second time the same day, with the same model and code: **45/48 (93.8%)**.
q17, q18 and q19 came back with no SQL, one after another, and the run recovered from q20 on; the error text
was not saved (the run log only kept the outcome), so the cause is unknown, and a transient API error is the likely reading.
A third run answered its first 7 questions correctly before Groq's free-tier daily token limit stopped it, and a later retry of q17 was correct.

| Run | Correct |
|---|---|
| 1 (this report) | 48/48 (100%) |
| 2 | 45/48 (93.8%) |
| **Both full runs** | **93/96 (96.9%)** |

The runner now prints the error for any failed question and saves partial runs, so the next repeat will show the cause.

## Reproduce

```
python -m evals.run_eval --model openai/gpt-oss-120b
```
