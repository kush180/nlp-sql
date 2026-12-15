import React, { useEffect, useState } from "react";
import { History, CheckCircle2, XCircle, Timer, Sparkles, Search, Trash2, ChevronRight, RotateCcw } from "lucide-react";
import { api } from "../api.js";
import ResultView from "../components/ResultView.jsx";
import { Button, Chip, Empty, Kpi, PageHeader, Spinner, fmt } from "../components/ui.jsx";

export default function QueryHistory({ state, onState, ask, toast }) {
  const [items, setItems] = useState(null);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const [open, setOpen] = useState(null);

  useEffect(() => {
    api.history().then(setItems).catch((e) => toast(e.message, "err"));
  }, [state.stats.queries]); // eslint-disable-line react-hooks/exhaustive-deps

  const clear = async () => {
    onState(await api.clearHistory());
    setItems([]);
  };

  if (items === null) return <div className="page"><Spinner /></div>;
  const ok = items.filter((a) => a.ok).length;
  const q = search.toLowerCase();
  const shown = items.filter(
    (a) => (!q || a.question.toLowerCase().includes(q) || a.sql.toLowerCase().includes(q)) &&
      (status === "all" || (status === "ok") === a.ok)
  );

  return (
    <div className="page">
      <PageHeader eyebrow="Log" title="Query History" subtitle="Every question asked this session, with its SQL and results." />
      {!items.length ? (
        <Empty icon={History} title="No queries yet" text="Questions you ask in the AI Analyst will show up here." />
      ) : (
        <>
          <div className="kpi-grid">
            <Kpi label="Total queries" value={fmt(items.length)} note="this session" icon={Sparkles} glow="#8B5CF6" />
            <Kpi label="Successful" value={fmt(ok)} note={`${Math.round((100 * ok) / items.length)}% success rate`} icon={CheckCircle2} glow="#34D399" />
            <Kpi label="Failed" value={fmt(items.length - ok)} note="errors or blocked" icon={XCircle} glow="#F87171" />
            <Kpi label="Avg. time" value={`${(items.reduce((s, a) => s + a.elapsed_s, 0) / items.length).toFixed(1)}s`} note="question → answer" icon={Timer} glow="#22D3EE" />
          </div>

          <div className="filters">
            <div className="search">
              <Search size={16} />
              <input placeholder="Search questions or SQL…" value={search} onChange={(e) => setSearch(e.target.value)} />
            </div>
            <div className="segmented">
              {[["all", "All"], ["ok", "Successful"], ["err", "Failed"]].map(([k, l]) => (
                <button key={k} className={status === k ? "active" : ""} onClick={() => setStatus(k)}>{l}</button>
              ))}
            </div>
            <Button icon={Trash2} onClick={clear}>Clear history</Button>
          </div>

          {!shown.length && <div className="muted pad">No queries match.</div>}
          <div className="history-list">
            {shown.map((a) => (
              <div key={a.id} className={`history-item ${open === a.id ? "open" : ""}`}>
                <button className="history-head" onClick={() => setOpen(open === a.id ? null : a.id)}>
                  <ChevronRight size={16} className="chev" />
                  {a.ok ? <CheckCircle2 size={17} className="ok-icon" /> : <XCircle size={17} className="err-icon" />}
                  <span className="history-q">{a.question}</span>
                  <span className="history-meta">
                    {a.ok ? <Chip kind="ok">{fmt(a.result.rows.length)} rows</Chip> : <Chip kind="err">failed</Chip>}
                    <span className="muted small">{new Date(a.created_at).toLocaleTimeString()}</span>
                  </span>
                </button>
                {open === a.id && (
                  <div className="history-body">
                    <div className="chips">
                      <Chip kind="info">{new Date(a.created_at).toLocaleString()}</Chip>
                      {a.tables.map((t) => <Chip key={t} kind="cyan">{t}</Chip>)}
                      {a.model && <Chip kind="info">{a.model}</Chip>}
                    </div>
                    <ResultView answer={a} editable={false} />
                    {state.tables.length > 0 && (
                      <div className="card-foot">
                        <Button icon={RotateCcw} onClick={() => ask(a.question)}>Ask again</Button>
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
