import React from "react";
import { Database, Table2, Rows3, Sparkles, History, ArrowRight, FolderOpen } from "lucide-react";
import { api } from "../api.js";
import { Button, Card, Chip, Empty, Kpi, PageHeader, ago, fmt } from "../components/ui.jsx";

export default function Dashboard({ state, onState, setPage, ask, toast }) {
  const { tables, stats, recent, files } = state;
  const rows = tables.reduce((s, t) => s + t.rows, 0);
  const cols = tables.reduce((s, t) => s + t.columns.length, 0);
  const loadSample = () => api.sample().then(onState).catch((e) => toast(e.message, "err"));
  const maxRows = Math.max(1, ...tables.map((t) => t.rows));

  return (
    <div className="page">
      <PageHeader eyebrow="Overview" title="Dashboard" subtitle="Your datasets and recent questions at a glance." />
      <div className="kpi-grid">
        <Kpi label="Datasets" value={fmt(files.filter((f) => f.tables.length).length)} note="files loaded" icon={Database} glow="#8B5CF6" />
        <Kpi label="Tables" value={fmt(tables.length)} note="in DuckDB" icon={Table2} glow="#22D3EE" />
        <Kpi label="Rows" value={fmt(rows)} note={`${cols} columns`} icon={Rows3} glow="#F472B6" />
        <Kpi label="Queries" value={fmt(stats.queries)}
          note={stats.queries ? `${Math.round((100 * stats.successful) / stats.queries)}% successful` : "none yet"} icon={Sparkles} glow="#34D399" />
      </div>

      {!tables.length ? (
        <Empty icon={FolderOpen} title="No data yet" text="Upload CSV, Excel, Parquet or JSON files in the sidebar, or try the sample dataset.">
          <Button variant="primary" icon={Database} onClick={loadSample}>Load sample dataset</Button>
        </Empty>
      ) : (
        <div className="grid-2">
          <Card title="Tables" icon={Table2} actions={<Button icon={ArrowRight} onClick={() => setPage("explorer")}>Explore</Button>}>
            <div className="list">
              {tables.map((t) => (
                <div className="list-row" key={t.name}>
                  <div className="list-main">
                    <div className="list-title">{t.name}</div>
                    <div className="list-sub">{t.source} · loaded {ago(t.loaded_at)}</div>
                    <div className="bar-track"><div className="bar-fill" style={{ width: `${(100 * t.rows) / maxRows}%` }} /></div>
                  </div>
                  <div className="chips">
                    <Chip kind="cyan">{fmt(t.rows)} rows</Chip>
                    <Chip kind="info">{t.columns.length} cols</Chip>
                  </div>
                </div>
              ))}
            </div>
          </Card>

          <Card title="Recent queries" icon={History}
            actions={stats.queries > 0 && <Button icon={ArrowRight} onClick={() => setPage("history")}>History</Button>}>
            {!recent.length && <div className="muted pad">No questions yet. Ask one in the AI Analyst.</div>}
            <div className="list">
              {recent.map((r) => (
                <button className="list-row clickable" key={r.id} onClick={() => ask(r.question)} title="Ask again">
                  <div className="list-main">
                    <div className="list-title">{r.question}</div>
                    <div className="list-sub">{ago(r.created_at)} · {r.elapsed_s.toFixed(1)}s</div>
                  </div>
                  {r.ok ? <Chip kind="ok">{fmt(r.rows)} rows</Chip> : <Chip kind="err">failed</Chip>}
                </button>
              ))}
            </div>
            <div className="card-foot">
              <Button variant="primary" icon={Sparkles} onClick={() => setPage("analyst")}>Ask a question</Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
