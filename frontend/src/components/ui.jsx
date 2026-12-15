import React, { useEffect, useRef } from "react";
import Plotly from "plotly.js-dist-min";

export const fmt = (n) => (typeof n === "number" ? n.toLocaleString() : n);

export function ago(iso) {
  const secs = (Date.now() - new Date(iso).getTime()) / 1000;
  if (secs < 60) return "just now";
  if (secs < 3600) return `${Math.floor(secs / 60)} min ago`;
  if (secs < 86400) return `${Math.floor(secs / 3600)} h ago`;
  return new Date(iso).toLocaleString();
}

export function PageHeader({ eyebrow, title, subtitle, actions }) {
  return (
    <header className="page-header">
      <div>
        <div className="eyebrow">{eyebrow}</div>
        <h1 className="title">{title}</h1>
        <p className="subtitle">{subtitle}</p>
      </div>
      {actions && <div className="header-actions">{actions}</div>}
    </header>
  );
}

export function Kpi({ label, value, note, icon: Icon, glow = "#8B5CF6" }) {
  return (
    <div className="kpi" style={{ "--glow": glow }}>
      <div className="kpi-top">
        <span>{label}</span>
        {Icon && (
          <span className="kpi-icon" style={{ color: glow }}>
            <Icon size={16} />
          </span>
        )}
      </div>
      <div className="kpi-value">{value}</div>
      {note && <div className="kpi-note">{note}</div>}
    </div>
  );
}

export const Chip = ({ kind = "info", children, title }) => (
  <span className={`chip ${kind}`} title={title}>
    {children}
  </span>
);

export const Card = ({ title, icon: Icon, children, className = "", actions }) => (
  <section className={`card ${className}`}>
    {title && (
      <div className="card-title">
        <span>
          {Icon && <Icon size={17} />} {title}
        </span>
        {actions}
      </div>
    )}
    {children}
  </section>
);

export function Empty({ icon: Icon, title, text, children }) {
  return (
    <div className="empty">
      {Icon && (
        <div className="empty-icon">
          <Icon size={26} />
        </div>
      )}
      <div className="empty-title">{title}</div>
      <div className="empty-text">{text}</div>
      {children && <div className="empty-actions">{children}</div>}
    </div>
  );
}

export function Button({ variant = "secondary", icon: Icon, children, ...props }) {
  return (
    <button className={`btn ${variant}`} {...props}>
      {Icon && <Icon size={16} />}
      {children && <span>{children}</span>}
    </button>
  );
}

export function Spinner({ size = 16 }) {
  return <span className="spinner" style={{ width: size, height: size }} />;
}

/** Renders a Plotly figure produced by the Python backend. */
export function Plot({ figure }) {
  const ref = useRef(null);
  useEffect(() => {
    if (!ref.current || !figure) return;
    const el = ref.current;
    Plotly.react(el, figure.data, { ...figure.layout, autosize: true }, { displaylogo: false, responsive: true });
    return () => Plotly.purge(el);
  }, [figure]);
  return <div ref={ref} className="plot" />;
}

/** Scrollable data table for {columns, rows} payloads. */
export function DataTable({ data, maxHeight = 420, render }) {
  if (!data) return null;
  return (
    <div className="table-wrap" style={{ maxHeight }}>
      <table className="data-table">
        <thead>
          <tr>
            {data.columns.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((row, i) => (
            <tr key={i}>
              {row.map((v, j) => (
                <td key={j} className={typeof v === "number" ? "num" : ""}>
                  {render ? render(data.columns[j], v, row) : formatCell(v)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function formatCell(v) {
  if (v === null || v === undefined) return <span className="null">null</span>;
  if (typeof v === "number") return Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: 4 });
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T00:00:00(\.000)?$/.test(v)) return v.slice(0, 10);
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(v)) return v.slice(0, 16).replace("T", " ");
  return String(v);
}

/** Minimal Markdown for LLM insights: bullet lists, paragraphs and **bold**. */
export function Markdown({ text }) {
  const lines = (text || "").split("\n").map((l) => l.trim()).filter(Boolean);
  const inline = (s) =>
    s.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
      part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong> : part
    );
  const blocks = [];
  let list = [];
  const flush = () => {
    if (list.length) blocks.push(<ul key={blocks.length}>{list}</ul>);
    list = [];
  };
  lines.forEach((l, i) => {
    const m = l.match(/^([-*•]|\d+[.)])\s+(.*)$/);
    if (m) list.push(<li key={i}>{inline(m[2])}</li>);
    else {
      flush();
      blocks.push(<p key={`p${i}`}>{inline(l)}</p>);
    }
  });
  flush();
  return <div className="markdown">{blocks}</div>;
}
