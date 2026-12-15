import React, { useEffect, useRef, useState } from "react";
import {
  LayoutDashboard, Table2, Sparkles, History, UploadCloud, FileSpreadsheet, X, Database, Trash2,
  Settings, ChevronDown, KeyRound, CircleCheck, CircleAlert,
} from "lucide-react";
import { api } from "../api.js";
import { Button, Spinner } from "./ui.jsx";

export const PAGES = [
  ["dashboard", "Dashboard", LayoutDashboard],
  ["explorer", "Data Explorer", Table2],
  ["analyst", "AI Analyst", Sparkles],
  ["history", "Query History", History],
];

function SettingsPanel({ state, onState, toast }) {
  const s = state.settings;
  const [open, setOpen] = useState(!s.has_key);
  const [key, setKey] = useState("");
  const [models, setModels] = useState({ models: [] });

  const loadModels = () => api.models().then(setModels).catch(() => setModels({ models: [] }));
  useEffect(() => {
    if (s.has_key) loadModels();
  }, [s.has_key]);

  const save = async (patch) => {
    try {
      onState(await api.settings(patch));
    } catch (e) {
      toast(e.message, "err");
    }
  };

  return (
    <div className="settings">
      <button className="settings-toggle" onClick={() => setOpen(!open)}>
        <Settings size={16} /> <span>Settings</span>
        <ChevronDown size={16} className={open ? "rot" : ""} />
      </button>
      {open && (
        <div className="settings-body">
          {!s.key_from_env && (
            <label className="field">
              Groq API key
              <div className="row gap-sm">
                <input type="password" placeholder={s.has_key ? "•••••••• (saved)" : "gsk_…"} value={key} onChange={(e) => setKey(e.target.value)} />
                <Button variant="primary" disabled={!key} onClick={() => save({ api_key: key }).then(() => setKey(""))}>Save</Button>
              </div>
            </label>
          )}
          <label className="field">
            Groq model
            {models.models.length ? (
              <select value={models.selected || s.model} onChange={(e) => { setModels({ ...models, selected: e.target.value }); save({ model: e.target.value }); }}>
                {models.models.map((m) => <option key={m}>{m}</option>)}
              </select>
            ) : (
              <input defaultValue={s.model} onBlur={(e) => e.target.value && save({ model: e.target.value })} />
            )}
            {models.error && s.has_key && <span className="muted small">{models.error}</span>}
          </label>
          <label className="field">
            Max rows returned
            <input type="number" min={10} max={100000} step={100} defaultValue={s.row_limit}
              onBlur={(e) => save({ row_limit: Number(e.target.value) })} />
          </label>
          <label className="toggle">
            <input type="checkbox" checked={s.with_insight} onChange={(e) => save({ with_insight: e.target.checked })} />
            <span className="slider" /> Generate text insights
          </label>
        </div>
      )}
      <div className={`status ${s.has_key ? "ok" : "err"}`}>
        {s.has_key ? <CircleCheck size={14} /> : <KeyRound size={14} />}
        {s.has_key ? "Groq connected" : "Add a Groq API key"}
      </div>
    </div>
  );
}

export default function Sidebar({ page, setPage, state, onState, toast }) {
  const input = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);

  const upload = async (files) => {
    if (!files?.length) return;
    setBusy(true);
    try {
      const res = await api.upload(files);
      onState(res.state);
      res.loaded.forEach((l) =>
        l.error ? toast(`Could not load ${l.name}: ${l.error}`, "err") : toast(`Loaded ${l.name} → ${l.tables.join(", ")}`, "ok")
      );
    } catch (e) {
      toast(e.message, "err");
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };
  const act = (fn) => async () => {
    try {
      onState(await fn());
    } catch (e) {
      toast(e.message, "err");
    }
  };
  const totalRows = state.tables.reduce((s, t) => s + t.rows, 0);

  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="logo">✦</div>
        <div>
          <div className="brand-name">Ask your data</div>
          <div className="brand-sub">Natural language → SQL</div>
        </div>
      </div>

      <nav className="nav">
        {PAGES.map(([id, label, Icon]) => (
          <button key={id} className={`nav-item ${page === id ? "active" : ""}`} onClick={() => setPage(id)}>
            <Icon size={18} /> <span>{label}</span>
          </button>
        ))}
      </nav>

      <div className="divider" />
      <div className="side-section">
        <Database size={15} /> Data
      </div>
      <div
        className={`dropzone ${dragging ? "drag" : ""}`}
        onClick={() => input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); upload(e.dataTransfer.files); }}
      >
        {busy ? <Spinner size={22} /> : <UploadCloud size={22} />}
        <div className="dz-title">{busy ? "Loading…" : "Drop files or browse"}</div>
        <div className="dz-sub">CSV, Excel, Parquet, JSON</div>
        <input ref={input} type="file" multiple hidden accept=".csv,.tsv,.txt,.xlsx,.xls,.xlsm,.parquet,.json,.jsonl"
          onChange={(e) => upload(e.target.files)} data-testid="file-input" />
      </div>

      {state.files.length > 0 && (
        <ul className="file-list">
          {state.files.map((f) => (
            <li key={f.id} className={f.error ? "error" : ""} title={f.error || f.tables.join(", ")}>
              <FileSpreadsheet size={15} />
              <span className="fname">{f.name}</span>
              <button className="icon-btn" aria-label={`Remove ${f.name}`} onClick={act(() => api.removeFile(f.id))}>
                <X size={14} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {state.tables.length > 0 && <div className="muted small side-pad">{totalRows.toLocaleString()} rows in {state.tables.length} table{state.tables.length > 1 ? "s" : ""}</div>}
      <div className="row gap-sm side-actions">
        {!state.files.some((f) => f.id === "sample") && (
          <Button icon={Database} onClick={act(api.sample)}>Sample</Button>
        )}
        {state.tables.length > 0 && <Button icon={Trash2} onClick={act(api.clearData)}>Clear all</Button>}
      </div>

      <div className="divider" />
      <SettingsPanel state={state} onState={onState} toast={toast} />
      {!state.settings.has_key && (
        <div className="muted small side-pad">
          <CircleAlert size={12} /> Get a free key at console.groq.com/keys
        </div>
      )}
    </aside>
  );
}
