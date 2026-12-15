import React, { useEffect, useMemo, useState } from "react";
import { Table2, Columns3, Rows3, Activity, Hash, Fingerprint, CircleSlash, MoveHorizontal } from "lucide-react";
import { api } from "../api.js";
import { Chip, DataTable, Empty, Kpi, PageHeader, Plot, Spinner, ago, fmt } from "../components/ui.jsx";

const clean = (v) => {
  if (v === null || v === undefined) return "";
  const s = String(v);
  if (["nan", "None", "NaT"].includes(s)) return "";
  if (/^\d{4}-\d{2}-\d{2}[ T]00:00:00/.test(s)) return s.slice(0, 10);
  if (/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}/.test(s)) return s.slice(0, 16).replace("T", " ");
  return s;
};

function ColumnsTab({ profile }) {
  if (!profile) return <Spinner />;
  const idx = Object.fromEntries(profile.columns.map((c, i) => [c, i]));
  return (
    <div className="table-wrap" style={{ maxHeight: 560 }}>
      <table className="data-table">
        <thead>
          <tr><th>Column</th><th>Type</th><th className="num">Distinct</th><th>Nulls</th><th>Min</th><th>Max</th><th className="num">Mean</th></tr>
        </thead>
        <tbody>
          {profile.rows.map((r) => {
            const nulls = Number(r[idx["null_%"]]) || 0;
            const mean = clean(r[idx.mean]);
            return (
              <tr key={r[idx.column]}>
                <td className="strong">{r[idx.column]}</td>
                <td><span className="type">{r[idx.type]}</span></td>
                <td className="num">{fmt(r[idx.distinct])}</td>
                <td>
                  <div className="null-bar"><div style={{ width: `${nulls}%` }} /></div>
                  <span className="small muted">{nulls.toFixed(1)}%</span>
                </td>
                <td>{clean(r[idx.min])}</td>
                <td>{clean(r[idx.max])}</td>
                <td className="num">{mean && !isNaN(Number(mean)) ? Number(mean).toLocaleString(undefined, { maximumFractionDigits: 2 }) : mean}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function RowsTab({ table }) {
  const [n, setN] = useState(25);
  const [data, setData] = useState(null);
  useEffect(() => {
    api.preview(table, n).then(setData).catch(() => setData(null));
  }, [table, n]);
  return (
    <div>
      <div className="row gap slider-row">
        <span className="muted">Rows to show</span>
        <input type="range" min={5} max={200} step={5} value={n} onChange={(e) => setN(Number(e.target.value))} />
        <Chip kind="info">{n}</Chip>
      </div>
      {data ? <DataTable data={data} maxHeight={520} /> : <Spinner />}
    </div>
  );
}

function ProfileTab({ table, info, profile }) {
  const cols = info.columns.map((c) => c.name);
  const first = cols.find((c) => !(c === "id" || c.endsWith("_id"))) || cols[0];
  const [col, setCol] = useState(first);
  const [chart, setChart] = useState(null);
  useEffect(() => setCol(first), [table]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    setChart(null);
    api.column(table, col).then(setChart).catch(() => setChart(null));
  }, [table, col]);

  const row = useMemo(() => {
    if (!profile) return null;
    const idx = Object.fromEntries(profile.columns.map((c, i) => [c, i]));
    const r = profile.rows.find((x) => x[idx.column] === col);
    return r && { type: r[idx.type], distinct: r[idx.distinct], nulls: Number(r[idx["null_%"]]) || 0, min: clean(r[idx.min]), max: clean(r[idx.max]) };
  }, [profile, col]);
  const short = (s) => (s.length > 14 ? s.slice(0, 13) + "…" : s);

  return (
    <div>
      <label className="field inline">
        Column
        <select value={col} onChange={(e) => setCol(e.target.value)}>
          {cols.map((c) => <option key={c}>{c}</option>)}
        </select>
      </label>
      {row && (
        <div className="kpi-grid">
          <Kpi label="Type" value={row.type} icon={Hash} glow="#8B5CF6" />
          <Kpi label="Distinct" value={fmt(row.distinct)} note="approximate" icon={Fingerprint} glow="#22D3EE" />
          <Kpi label="Nulls" value={`${row.nulls.toFixed(1)}%`} note="of rows" icon={CircleSlash} glow={row.nulls ? "#FBBF24" : "#34D399"} />
          <Kpi label="Range" value={`${short(row.min)} → ${short(row.max)}`} note="min → max" icon={MoveHorizontal} glow="#F472B6" />
        </div>
      )}
      <div className="card flat">{chart ? <Plot figure={chart.figure} /> : <div className="pad"><Spinner /></div>}</div>
    </div>
  );
}

export default function Explorer({ state }) {
  const names = state.tables.map((t) => t.name);
  const [table, setTable] = useState(names[0]);
  const [tab, setTab] = useState("columns");
  const [profile, setProfile] = useState(null);
  const current = names.includes(table) ? table : names[0];
  const info = state.tables.find((t) => t.name === current);

  useEffect(() => {
    if (!current) return;
    setProfile(null);
    api.profile(current).then(setProfile).catch(() => setProfile(null));
  }, [current, state.data_version]);

  return (
    <div className="page">
      <PageHeader eyebrow="Data" title="Data Explorer" subtitle="Browse uploaded files, inspect columns, data types and sample rows." />
      {!info ? (
        <Empty icon={Table2} title="Nothing to explore yet" text="Upload a dataset in the sidebar to see its tables here." />
      ) : (
        <>
          <div className="table-picker">
            {state.tables.map((t) => (
              <button key={t.name} className={`table-pill ${t.name === current ? "active" : ""}`} onClick={() => setTable(t.name)}>
                <Table2 size={15} />
                <span>{t.name}</span>
                <span className="pill-count">{fmt(t.rows)}</span>
              </button>
            ))}
          </div>
          <div className="chips meta">
            <Chip kind="cyan">{fmt(info.rows)} rows</Chip>
            <Chip kind="info">{info.columns.length} columns</Chip>
            <Chip kind="info">from {info.source}</Chip>
            <Chip kind="ok">loaded {ago(info.loaded_at)}</Chip>
          </div>
          <div className="tabs">
            {[["columns", "Columns", Columns3], ["rows", "Sample rows", Rows3], ["profile", "Column profile", Activity]].map(([k, l, Icon]) => (
              <button key={k} className={`tab ${tab === k ? "active" : ""}`} onClick={() => setTab(k)}>
                <Icon size={15} /> {l}
              </button>
            ))}
          </div>
          <div className="tab-body">
            {tab === "columns" && <ColumnsTab profile={profile} />}
            {tab === "rows" && <RowsTab table={current} />}
            {tab === "profile" && <ProfileTab table={current} info={info} profile={profile} />}
          </div>
        </>
      )}
    </div>
  );
}

