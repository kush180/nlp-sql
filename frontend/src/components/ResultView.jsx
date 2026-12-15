import React, { useEffect, useState } from "react";
import { AlertTriangle, BarChart3, Code2, Download, Play, Sparkles, Table2, Copy, Check } from "lucide-react";
import { api } from "../api.js";
import { Button, Chip, DataTable, Kpi, Markdown, Plot, Spinner, formatCell } from "./ui.jsx";

const CHART_TYPES = [
  ["bar", "Bar"], ["hbar", "Horizontal bar"], ["line", "Line"], ["area", "Area"], ["scatter", "Scatter"],
  ["pie", "Pie"], ["donut", "Donut"], ["histogram", "Histogram"], ["none", "No chart"],
];

function toCsv(result) {
  const esc = (v) => {
    if (v === null || v === undefined) return "";
    const s = String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [result.columns.map(esc).join(","), ...result.rows.map((r) => r.map(esc).join(","))].join("\n");
}

function download(result) {
  const blob = new Blob([toCsv(result)], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: "result.csv" });
  a.click();
  URL.revokeObjectURL(url);
}

function ChartPanel({ answer }) {
  const [chart, setChart] = useState(answer.chart);
  const [busy, setBusy] = useState(false);
  useEffect(() => setChart(answer.chart), [answer.chart]);
  const columns = answer.result.columns;

  const change = async (patch) => {
    const spec = { kind: chart.kind === "metric" ? "bar" : chart.kind, x: chart.x, y: chart.y, ...patch };
    setBusy(true);
    try {
      setChart(await api.rechart(answer.id, spec));
    } catch (e) {
      setChart({ ...chart, error: e.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="chart-toolbar">
        <label>
          Type
          <select value={chart.kind === "metric" ? "none" : chart.kind} onChange={(e) => change({ kind: e.target.value })}>
            {CHART_TYPES.map(([k, l]) => (
              <option key={k} value={k}>{l}</option>
            ))}
          </select>
        </label>
        <label>
          X / labels
          <select value={chart.x || ""} onChange={(e) => change({ x: e.target.value })}>
            <option value="">auto</option>
            {columns.map((c) => <option key={c}>{c}</option>)}
          </select>
        </label>
        <label>
          Y / values
          <select value={chart.y || ""} onChange={(e) => change({ y: e.target.value || null })}>
            <option value="">auto</option>
            {columns.map((c) => <option key={c}>{c}</option>)}
          </select>
        </label>
        {busy && <Spinner />}
        {chart.requested && <Chip kind="info">{chart.label} chart, as requested</Chip>}
      </div>
      {chart.metric ? (
        <div className="metric-wrap">
          <Kpi label={chart.metric.label.replace(/_/g, " ")} value={formatCell(chart.metric.value)} note="Single value result" icon={Sparkles} />
        </div>
      ) : chart.figure ? (
        <Plot figure={chart.figure} />
      ) : (
        <div className="muted pad">{chart.error ? `Chart unavailable: ${chart.error}` : "No chart for this result. Pick a type above."}</div>
      )}
    </div>
  );
}

function SqlPanel({ answer, onUpdate, editable }) {
  const [sql, setSql] = useState(answer.sql);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  useEffect(() => setSql(answer.sql), [answer.sql]);

  const run = async () => {
    setBusy(true);
    try {
      onUpdate(await api.rerun(answer.id, sql));
    } catch (e) {
      onUpdate({ ...answer, error: e.message, ok: false });
    } finally {
      setBusy(false);
    }
  };
  const copy = () => {
    navigator.clipboard?.writeText(sql);
    setCopied(true);
    setTimeout(() => setCopied(false), 1200);
  };

  return (
    <div className="sql-panel">
      <textarea
        className="sql-editor" value={sql} readOnly={!editable} spellCheck={false}
        rows={Math.min(14, Math.max(4, sql.split("\n").length + 1))}
        onChange={(e) => setSql(e.target.value)}
        onKeyDown={(e) => (e.ctrlKey || e.metaKey) && e.key === "Enter" && editable && run()}
      />
      <div className="row gap">
        {editable && (
          <Button variant="primary" icon={busy ? undefined : Play} onClick={run} disabled={busy || sql.trim() === answer.sql.trim()}>
            {busy ? "Running…" : "Run edited SQL"}
          </Button>
        )}
        <Button icon={copied ? Check : Copy} onClick={copy}>{copied ? "Copied" : "Copy"}</Button>
        {editable && <span className="muted small">Only read-only SELECT queries can run. Ctrl+Enter runs.</span>}
      </div>
    </div>
  );
}

/** Insight, chart, table and SQL for one answer. */
export default function ResultView({ answer, onUpdate = () => {}, editable = true }) {
  const [tab, setTab] = useState(answer.ok ? "chart" : "sql");
  useEffect(() => {
    if (!answer.ok) setTab("sql");
  }, [answer.ok]);
  const tabs = answer.ok
    ? [["chart", "Chart", BarChart3], ["table", "Table", Table2], ["sql", "SQL", Code2]]
    : [["sql", "SQL", Code2]];

  return (
    <div className="result">
      {answer.explanation && <div className="muted">{answer.explanation}</div>}
      <div className="chips">
        {answer.ok && <Chip kind="ok">{fmt(answer.result.rows.length)} rows{answer.truncated ? " (limited)" : ""}</Chip>}
        {answer.elapsed_s > 0 && <Chip kind="cyan">{answer.elapsed_s.toFixed(1)}s</Chip>}
        {answer.ok && answer.chart && !["none", "metric"].includes(answer.chart.kind) && <Chip kind="info">{answer.chart.label}</Chip>}
      </div>
      {answer.error && (
        <div className="alert">
          <AlertTriangle size={16} /> <span>{answer.error}</span>
        </div>
      )}
      {answer.ok && answer.insight && (
        <div className="insight">
          <div className="insight-title">
            <Sparkles size={13} /> Insights
          </div>
          <Markdown text={answer.insight} />
        </div>
      )}
      <div className="tabs">
        {tabs.map(([k, label, Icon]) => (
          <button key={k} className={`tab ${tab === k ? "active" : ""}`} onClick={() => setTab(k)}>
            <Icon size={15} /> {label}
          </button>
        ))}
        {answer.ok && (
          <button className="tab right" onClick={() => download(answer.result)}>
            <Download size={15} /> CSV
          </button>
        )}
      </div>
      <div className="tab-body">
        {tab === "chart" && answer.ok && <ChartPanel answer={answer} />}
        {tab === "table" && answer.ok && <DataTable data={answer.result} />}
        {tab === "sql" && <SqlPanel answer={answer} onUpdate={onUpdate} editable={editable} />}
      </div>
    </div>
  );
}

const fmt = (n) => n.toLocaleString();
