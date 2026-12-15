"""Pick and build a simple chart for a query result."""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd
import plotly.express as px

CHART_TYPES = ["bar", "hbar", "line", "area", "scatter", "pie", "donut", "histogram"]
CHART_LABELS = {
    "bar": "Bar",
    "hbar": "Horizontal bar",
    "line": "Line",
    "area": "Area",
    "scatter": "Scatter",
    "pie": "Pie",
    "donut": "Donut",
    "histogram": "Histogram",
    "none": "No chart",
}
MAX_CATEGORIES = 30

# Phrases in a question that ask for a specific chart type. Checked in order,
# so more specific phrases ("horizontal bar", "donut") win over generic ones.
_REQUEST_PATTERNS = [
    ("hbar", r"horizontal\s+bar"),
    ("donut", r"\b(donut|doughnut|ring)\s*(chart|graph|plot)?\b"),
    ("pie", r"\bpie\b"),
    ("histogram", r"\bhistogram|\bdistribution\s+(chart|graph|plot)"),
    ("scatter", r"\bscatter"),
    ("area", r"\barea\s*(chart|graph|plot)"),
    ("line", r"\bline\s*(chart|graph|plot)|\btrend\s*line"),
    ("bar", r"\b(bar|column)\s*(chart|graph|plot)?s?\b"),
]


@dataclass
class ChartSpec:
    kind: str  # one of CHART_TYPES, "metric" or "none"
    x: str | None = None
    y: str | None = None
    color: str | None = None
    requested: bool = False  # True when the user asked for this chart type


def detect_requested_chart(question: str) -> str | None:
    """Return the chart type explicitly asked for in the question, if any."""
    q = question.lower()
    for kind, pattern in _REQUEST_PATTERNS:
        if re.search(pattern, q):
            return kind
    return None


def _normalize_kind(kind: str | None) -> str | None:
    if not kind:
        return None
    k = str(kind).lower().strip().replace(" ", "").replace("_", "").replace("-", "")
    aliases = {
        "horizontalbar": "hbar", "barh": "hbar", "column": "bar", "doughnut": "donut",
        "hist": "histogram", "scatterplot": "scatter", "linechart": "line", "piechart": "pie",
    }
    k = aliases.get(k, k)
    return k if k in CHART_TYPES or k == "none" else None


def _is_temporal(s: pd.Series) -> bool:
    if pd.api.types.is_datetime64_any_dtype(s):
        return True
    name = str(s.name).lower()
    if any(k in name for k in ("year", "month", "date", "week", "quarter")):
        if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_string_dtype(s) or s.dtype == object:
            return True
    return False


def _column_roles(df: pd.DataFrame) -> tuple[list[str], list[str], list[str]]:
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and not _is_temporal(df[c])]
    temporal = [c for c in df.columns if _is_temporal(df[c])]
    categorical = [c for c in df.columns if c not in numeric and c not in temporal]
    return numeric, temporal, categorical


def suggest_chart(df: pd.DataFrame) -> ChartSpec:
    """Choose a reasonable default chart from the shape and types of the result."""
    if df.empty:
        return ChartSpec("none")
    if df.shape == (1, 1):
        return ChartSpec("metric", y=df.columns[0])

    numeric, temporal, categorical = _column_roles(df)

    if temporal and numeric:
        color = categorical[0] if categorical and df[categorical[0]].nunique() <= 10 else None
        return ChartSpec("line", x=temporal[0], y=numeric[0], color=color)
    if categorical and numeric:
        x = categorical[0]
        color = categorical[1] if len(categorical) > 1 and df[categorical[1]].nunique() <= 10 else None
        return ChartSpec("bar", x=x, y=numeric[0], color=color)
    if len(numeric) >= 2:
        return ChartSpec("scatter", x=numeric[0], y=numeric[1])
    if len(numeric) == 1 and len(df) > 1:
        return ChartSpec("histogram", x=numeric[0])
    return ChartSpec("none")


def resolve_chart(df: pd.DataFrame, question: str = "", llm_chart: dict | None = None) -> ChartSpec:
    """Combine the user's explicit request, the model's suggestion and the data's shape.

    Priority for the chart type: what the question asks for > what the model chose >
    the heuristic in suggest_chart. Columns from the model are used only if they
    exist in the result; otherwise sensible ones are picked for the chosen type.
    """
    requested = detect_requested_chart(question)
    llm_chart = llm_chart or {}
    llm_kind = _normalize_kind(llm_chart.get("type"))
    default = suggest_chart(df)

    if df.empty:
        return ChartSpec("none")
    if requested is None and default.kind == "metric":
        return default

    kind = requested or llm_kind or default.kind
    if kind in ("none", "metric"):
        return ChartSpec(kind)

    cols = list(df.columns)
    x = llm_chart.get("x") if llm_chart.get("x") in cols else None
    y = llm_chart.get("y") if llm_chart.get("y") in cols else None
    color = llm_chart.get("color") if llm_chart.get("color") in cols else None

    numeric, temporal, categorical = _column_roles(df)
    labels = categorical + temporal + [c for c in numeric if c not in categorical + temporal]

    def first(options: list[str], exclude: tuple = ()) -> str | None:
        return next((c for c in options if c not in exclude), None)

    if kind in ("pie", "donut", "bar", "hbar"):
        x = x or first(categorical) or first(temporal) or first(labels)
        y = y if (y and y != x) else first(numeric, (x,))
    elif kind in ("line", "area"):
        x = x or first(temporal) or first(categorical) or first(labels)
        y = y if (y and y != x) else first(numeric, (x,))
    elif kind == "scatter":
        x = x if x in numeric else first(numeric)
        y = y if (y in numeric and y != x) else first(numeric, (x,))
    elif kind == "histogram":
        x = x if x in numeric else (first(numeric) or x or cols[0])
        y = None

    if kind in ("pie", "donut"):
        color = None
    if color in (x, y):
        color = None
    if kind in ("pie", "donut", "bar", "hbar", "line", "area", "scatter") and (x is None or y is None):
        # The result lacks the columns this chart needs; fall back to the heuristic.
        return default
    return ChartSpec(kind, x=x, y=y, color=color, requested=requested is not None)


def build_chart(df: pd.DataFrame, spec: ChartSpec):
    """Return a Plotly figure for the spec, or None if it does not apply."""
    if spec.kind in ("none", "metric") or df.empty:
        return None
    data = df
    if spec.kind in ("bar", "hbar", "pie", "donut") and spec.x and spec.y and data[spec.x].nunique() > MAX_CATEGORIES:
        top = data.groupby(spec.x, dropna=False)[spec.y].sum().nlargest(MAX_CATEGORIES).index
        data = data[data[spec.x].isin(top)]
    if spec.kind in ("line", "area") and spec.x:
        data = data.sort_values(spec.x)

    if spec.kind == "bar":
        fig = px.bar(data, x=spec.x, y=spec.y, color=spec.color)
    elif spec.kind == "hbar":
        fig = px.bar(data, x=spec.y, y=spec.x, color=spec.color, orientation="h")
        fig.update_yaxes(autorange="reversed")
    elif spec.kind == "line":
        fig = px.line(data, x=spec.x, y=spec.y, color=spec.color, markers=True)
    elif spec.kind == "area":
        fig = px.area(data, x=spec.x, y=spec.y, color=spec.color)
    elif spec.kind == "scatter":
        fig = px.scatter(data, x=spec.x, y=spec.y, color=spec.color)
    elif spec.kind in ("pie", "donut"):
        fig = px.pie(data, names=spec.x, values=spec.y, hole=0.45 if spec.kind == "donut" else 0)
        fig.update_traces(textposition="inside", textinfo="percent+label")
    elif spec.kind == "histogram":
        fig = px.histogram(data, x=spec.x, color=spec.color)
    else:
        return None
    fig.update_layout(margin=dict(l=10, r=10, t=30, b=10), height=420)
    return fig


# ---------------------------------------------------------------- dark theme
CHART_COLORS = ["#8B5CF6", "#22D3EE", "#F472B6", "#FBBF24", "#34D399", "#60A5FA", "#FB923C", "#A3E635", "#E879F9", "#2DD4BF"]
_BG, _SURFACE_2, _BORDER, _TEXT, _MUTED = "#0A0E17", "#161E2F", "#222C40", "#E6EAF2", "#8B95A9"
px.defaults.template = "plotly_dark"
px.defaults.color_discrete_sequence = CHART_COLORS


def style_figure(fig, height: int = 400):
    """Apply the app's dark theme to a Plotly figure."""
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        colorway=CHART_COLORS,
        font=dict(family="Inter, sans-serif", color=_TEXT, size=12),
        margin=dict(l=8, r=8, t=24, b=8),
        height=height,
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=_MUTED)),
        hoverlabel=dict(bgcolor=_SURFACE_2, bordercolor=_BORDER, font=dict(color=_TEXT)),
    )
    fig.update_xaxes(gridcolor="rgba(255,255,255,0.05)", zerolinecolor="rgba(255,255,255,0.08)", linecolor=_BORDER)
    fig.update_yaxes(gridcolor="rgba(255,255,255,0.05)", zerolinecolor="rgba(255,255,255,0.08)", linecolor=_BORDER)
    for trace in fig.data:
        if trace.type == "pie":
            trace.marker.line.color = _BG
            trace.marker.line.width = 2
        if trace.type in ("bar", "histogram"):
            trace.marker.line.width = 0
    return fig
