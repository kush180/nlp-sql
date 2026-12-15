"""Dark analytics look: CSS for Streamlit, Plotly styling and small HTML building blocks."""

from __future__ import annotations

import html

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# Palette
BG = "#0A0E17"
SURFACE = "#111725"
SURFACE_2 = "#161E2F"
BORDER = "#222C40"
TEXT = "#E6EAF2"
MUTED = "#8B95A9"
PRIMARY = "#8B5CF6"  # violet
ACCENT = "#22D3EE"  # cyan
SUCCESS = "#34D399"
DANGER = "#F87171"
WARNING = "#FBBF24"
CHART_COLORS = ["#8B5CF6", "#22D3EE", "#F472B6", "#FBBF24", "#34D399", "#60A5FA", "#FB923C", "#A3E635", "#E879F9", "#2DD4BF"]

px.defaults.template = "plotly_dark"
px.defaults.color_discrete_sequence = CHART_COLORS

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap');

html, body, .stApp, p, li, label, h1, h2, h3, h4, h5, h6, button, input, select, .stMarkdown {{
  font-family: 'Inter', system-ui, -apple-system, Segoe UI, sans-serif;
}}
code, pre, .stTextArea textarea {{ font-family: 'JetBrains Mono', ui-monospace, monospace !important; }}
div[data-testid="stChatInput"] textarea {{ font-family: 'Inter', system-ui, sans-serif !important; font-size: 0.95rem; }}

/* App background with a soft glow */
.stApp {{
  background:
    radial-gradient(1200px 600px at 85% -10%, rgba(139,92,246,0.14), transparent 60%),
    radial-gradient(900px 500px at -10% 110%, rgba(34,211,238,0.08), transparent 60%),
    {BG};
}}
header[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 2.2rem; padding-bottom: 6rem; max-width: 1320px; }}

/* Sidebar */
section[data-testid="stSidebar"] {{
  background: linear-gradient(180deg, #0D1220 0%, #0A0E17 100%);
  border-right: 1px solid {BORDER};
}}
section[data-testid="stSidebar"] .block-container {{ padding-top: 1rem; }}

/* Sidebar navigation (buttons inside the container keyed "nav") */
.st-key-nav {{ gap: 4px !important; }}
.st-key-nav .stButton > button {{
  justify-content: flex-start; text-align: left; padding: 9px 14px; border-radius: 11px;
  background: transparent; border: 1px solid transparent; color: {MUTED}; font-weight: 500;
}}
.st-key-nav .stButton > button:hover {{ background: {SURFACE_2}; color: {TEXT}; box-shadow: none; border-color: transparent; }}
.st-key-nav .stButton > button[kind="primary"] {{
  background: linear-gradient(90deg, rgba(139,92,246,0.28), rgba(34,211,238,0.06));
  border: 1px solid rgba(139,92,246,0.5); color: #FFFFFF;
}}
.st-key-nav .stButton > button p {{ font-size: 0.95rem; }}
.st-key-nav .stButton > button > div {{ justify-content: flex-start; width: 100%; gap: 10px; }}

/* Insight callout (containers keyed "insight-...") */
[class*="st-key-insight"] {{
  border-left: 3px solid {PRIMARY}; background: linear-gradient(90deg, rgba(139,92,246,0.12), rgba(139,92,246,0.02));
  padding: 12px 16px 4px 16px; border-radius: 0 12px 12px 0; margin: 6px 0 10px 0;
}}
[class*="st-key-insight"] p, [class*="st-key-insight"] li {{ font-size: 0.95rem; }}

/* Bordered containers become cards */
div[data-testid="stVerticalBlockBorderWrapper"]:has(> div > div[data-testid="stVerticalBlock"]) {{
  border-radius: 16px;
}}
div[data-testid="stVerticalBlockBorderWrapper"] {{
  background: linear-gradient(180deg, rgba(22,30,47,0.75), rgba(17,23,37,0.75));
  border-color: {BORDER} !important;
  border-radius: 16px !important;
}}

/* Buttons */
.stButton > button, .stDownloadButton > button {{
  border-radius: 10px; border: 1px solid {BORDER}; background: {SURFACE_2};
  transition: all .15s ease;
}}
.stButton > button:hover, .stDownloadButton > button:hover {{
  border-color: {PRIMARY}; color: #fff; box-shadow: 0 0 0 3px rgba(139,92,246,0.18);
}}
.stButton > button[kind="primary"] {{
  background: linear-gradient(90deg, {PRIMARY}, #6D28D9); border: none; color: white;
}}

/* Inputs */
.stTextInput input, .stNumberInput input, .stTextArea textarea, div[data-baseweb="select"] > div {{
  background: {SURFACE} !important; border-radius: 10px !important;
}}
.stTextArea textarea {{ font-size: 0.86rem; line-height: 1.5; }}

/* Tabs */
.stTabs [data-baseweb="tab-list"] {{ gap: 6px; border-bottom: 1px solid {BORDER}; }}
.stTabs [data-baseweb="tab"] {{
  background: transparent; border-radius: 10px 10px 0 0; padding: 8px 14px; color: {MUTED};
}}
.stTabs [aria-selected="true"] {{ color: {TEXT} !important; }}
.stTabs [data-baseweb="tab-highlight"] {{ background: linear-gradient(90deg, {PRIMARY}, {ACCENT}); height: 3px; }}

/* Dataframes and expanders */
div[data-testid="stDataFrame"] {{ border: 1px solid {BORDER}; border-radius: 12px; overflow: hidden; }}
div[data-testid="stExpander"] details {{ border: 1px solid {BORDER}; border-radius: 12px; background: {SURFACE}; }}

/* File uploader */
section[data-testid="stFileUploaderDropzone"] {{
  background: {SURFACE}; border: 1px dashed #33405C; border-radius: 12px;
}}

/* Chat */
div[data-testid="stChatMessage"] {{ background: transparent; padding: 0.4rem 0; }}
div[data-testid="stChatInput"] {{ border-radius: 14px; }}
div[data-testid="stBottomBlockContainer"] {{ background: linear-gradient(180deg, transparent, {BG} 35%); }}

/* Custom components */
.nlp-brand {{ display:flex; align-items:center; gap:10px; margin: 4px 0 18px 0; }}
.nlp-logo {{
  width: 38px; height: 38px; border-radius: 11px; display:grid; place-items:center;
  background: linear-gradient(135deg, {PRIMARY}, {ACCENT}); font-size: 19px;
  box-shadow: 0 6px 24px rgba(139,92,246,0.35);
}}
.nlp-brand-name {{ font-weight: 800; font-size: 1.12rem; letter-spacing: -0.01em; color: {TEXT}; line-height: 1.1; }}
.nlp-brand-sub {{ font-size: 0.75rem; color: {MUTED}; }}

.nlp-header {{ margin-bottom: 1.4rem; }}
.nlp-eyebrow {{ color: {ACCENT}; font-size: 0.78rem; font-weight: 600; letter-spacing: .12em; text-transform: uppercase; }}
.nlp-title {{
  font-size: 2.1rem; font-weight: 800; letter-spacing: -0.02em; margin: 2px 0 4px 0;
  background: linear-gradient(90deg, #FFFFFF 10%, #C4B5FD 60%, {ACCENT});
  -webkit-background-clip: text; background-clip: text; color: transparent;
}}
.nlp-subtitle {{ color: {MUTED}; font-size: 0.98rem; }}

.nlp-kpi {{
  position: relative; overflow: hidden; padding: 18px 18px 16px; border-radius: 16px;
  background: linear-gradient(180deg, {SURFACE_2}, {SURFACE}); border: 1px solid {BORDER};
  height: 100%;
}}
.nlp-kpi::after {{
  content:""; position:absolute; inset:auto -30% -60% auto; width: 160px; height: 160px; border-radius: 50%;
  background: radial-gradient(circle, var(--glow), transparent 70%); opacity: .35;
}}
.nlp-kpi-top {{ display:flex; align-items:center; justify-content:space-between; color:{MUTED}; font-size:.82rem; font-weight:500; }}
.nlp-kpi-icon {{ width:30px; height:30px; border-radius:9px; display:grid; place-items:center; background: rgba(255,255,255,0.05); }}
.nlp-kpi-value {{ font-size: 1.9rem; font-weight: 800; color: {TEXT}; margin-top: 8px; letter-spacing: -0.02em; }}
.nlp-kpi-note {{ font-size: .78rem; color: {MUTED}; margin-top: 2px; }}

.nlp-section {{ font-weight: 700; font-size: 1.05rem; color: {TEXT}; margin: 0 0 .6rem 0; display:flex; gap:8px; align-items:center; }}
.nlp-muted {{ color: {MUTED}; font-size: .86rem; }}

.nlp-chip {{
  display:inline-flex; align-items:center; gap:6px; padding: 3px 10px; border-radius: 999px;
  font-size: .74rem; font-weight: 600; border: 1px solid; white-space: nowrap;
}}
.nlp-chip.ok {{ color:{SUCCESS}; border-color: rgba(52,211,153,.35); background: rgba(52,211,153,.08); }}
.nlp-chip.err {{ color:{DANGER}; border-color: rgba(248,113,113,.35); background: rgba(248,113,113,.08); }}
.nlp-chip.info {{ color:#C4B5FD; border-color: rgba(139,92,246,.4); background: rgba(139,92,246,.10); }}
.nlp-chip.cyan {{ color:{ACCENT}; border-color: rgba(34,211,238,.35); background: rgba(34,211,238,.08); }}

.nlp-row {{
  display:flex; align-items:center; justify-content:space-between; gap: 12px;
  padding: 11px 4px; border-bottom: 1px solid {BORDER};
}}
.nlp-row:last-child {{ border-bottom: none; }}
.nlp-row-main {{ min-width: 0; }}
.nlp-row-title {{ color:{TEXT}; font-weight: 600; font-size: .93rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.nlp-row-sub {{ color:{MUTED}; font-size: .78rem; margin-top: 2px; }}

.nlp-empty {{
  text-align:center; padding: 46px 20px; border: 1px dashed #33405C; border-radius: 16px; background: rgba(17,23,37,.6);
}}
.nlp-empty-icon {{ font-size: 2.2rem; }}
.nlp-empty-title {{ font-weight: 700; color: {TEXT}; margin-top: 8px; font-size: 1.1rem; }}
.nlp-empty-text {{ color:{MUTED}; margin-top: 4px; }}

.nlp-insight {{
  border-left: 3px solid {PRIMARY}; background: linear-gradient(90deg, rgba(139,92,246,0.10), transparent);
  padding: 10px 14px; border-radius: 0 12px 12px 0; margin: 6px 0 10px 0;
}}
.nlp-insight-title {{ font-size: .78rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: #C4B5FD; margin-bottom: 4px; }}

.nlp-type {{ font-family: 'JetBrains Mono', monospace; font-size: .75rem; color: {ACCENT}; }}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(text: object) -> str:
    return html.escape(str(text))


def page_header(eyebrow: str, title: str, subtitle: str) -> None:
    st.markdown(
        f'<div class="nlp-header"><div class="nlp-eyebrow">{esc(eyebrow)}</div>'
        f'<div class="nlp-title">{esc(title)}</div><div class="nlp-subtitle">{esc(subtitle)}</div></div>',
        unsafe_allow_html=True,
    )


def kpi_card(label: str, value: str, icon: str, note: str = "", glow: str = PRIMARY) -> str:
    return (
        f'<div class="nlp-kpi" style="--glow:{glow}">'
        f'<div class="nlp-kpi-top"><span>{esc(label)}</span><span class="nlp-kpi-icon">{icon}</span></div>'
        f'<div class="nlp-kpi-value">{esc(value)}</div>'
        f'<div class="nlp-kpi-note">{esc(note)}</div></div>'
    )


def chip(text: str, kind: str = "info") -> str:
    return f'<span class="nlp-chip {kind}">{esc(text)}</span>'


def section_title(text: str, icon: str = "") -> None:
    st.markdown(f'<div class="nlp-section">{icon} {esc(text)}</div>', unsafe_allow_html=True)


def empty_state(icon: str, title: str, text: str) -> None:
    st.markdown(
        f'<div class="nlp-empty"><div class="nlp-empty-icon">{icon}</div>'
        f'<div class="nlp-empty-title">{esc(title)}</div><div class="nlp-empty-text">{esc(text)}</div></div>',
        unsafe_allow_html=True,
    )


def style_figure(fig: go.Figure, height: int = 400) -> go.Figure:
    """Apply the dark theme to a Plotly figure."""
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        colorway=CHART_COLORS,
        font=dict(family="Inter, sans-serif", color=TEXT, size=12),
        margin=dict(l=8, r=8, t=24, b=8),
        height=height,
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=MUTED)),
        hoverlabel=dict(bgcolor=SURFACE_2, bordercolor=BORDER, font=dict(color=TEXT)),
    )
    fig.update_xaxes(gridcolor="rgba(255,255,255,0.05)", zerolinecolor="rgba(255,255,255,0.08)", linecolor=BORDER)
    fig.update_yaxes(gridcolor="rgba(255,255,255,0.05)", zerolinecolor="rgba(255,255,255,0.08)", linecolor=BORDER)
    for trace in fig.data:
        if trace.type == "pie":
            trace.marker.line.color = BG
            trace.marker.line.width = 2
        if trace.type in ("bar", "histogram"):
            trace.marker.line.width = 0
    return fig
