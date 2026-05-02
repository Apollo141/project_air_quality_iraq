# =============================================================================
#  AIR QUALITY & CLIMATE INTELLIGENCE — BI DASHBOARD
#  Architecture: Tableau-grid emulation via Streamlit columns + containers
#  Data: Open-Meteo Air Quality API (no auth required)
#  Stack: Streamlit · Plotly Graph Objects · Requests · Pandas · NumPy
#
#  Layout Map (Tableau sheet architecture):
#  ┌──────────────────────────────────────────────────────────────┐
#  │  HEADER BAR  (logo · title · last-refresh timestamp)        │
#  ├─────────────┬──────────────┬───────────────────────────────┤
#  │  FILTER BAR │ City ▾       │ ○ 24h  ○ 3d  ● 7d  [Refresh] │
#  ├──────┬──────┴──────┬───────┴──────┬───────────────────────┤
#  │ BAN  │    BAN      │    BAN       │    BAN (AQI Status)   │
#  ├──────┴─────────────┴──────────────┴───────────────────────┤
#  │           MAIN TIME-SERIES CHART  (100% width)            │
#  ├────────────────────────────┬──────────────────────────────┤
#  │   HEATMAP (Hour × Day)     │  DAILY AVERAGE RANKED BAR   │
#  ├────────────────────────────┴──────────────────────────────┤
#  │   CO SPARKLINE + PEAK / MEAN / MIN STATS                  │
#  └───────────────────────────────────────────────────────────┘
#
#  pip install streamlit plotly requests pandas numpy
#  streamlit run app.py
# =============================================================================

import streamlit as st
import requests
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import pandas as pd
import numpy as np
from datetime import datetime, timedelta


# ─────────────────────────────────────────────────────────────────────────────
#  §0  PAGE CONFIG  (must be first Streamlit call)
# ─────────────────────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="AQ Intelligence Dashboard",
    page_icon="🌐",
    layout="wide",
    initial_sidebar_state="collapsed",
)


# ─────────────────────────────────────────────────────────────────────────────
#  §1  DESIGN SYSTEM  — single source of truth for every color, size, font
#      Changing a value here cascades everywhere: CSS, Plotly, HTML cards.
# ─────────────────────────────────────────────────────────────────────────────

DS = {
    # Canvas
    "bg_page":        "#0d1117",
    "bg_surface":     "#161b27",
    "bg_card":        "#1c2333",
    "bg_hover":       "#212840",
    # Borders
    "border":         "#2a3347",
    "border_subtle":  "#1e2736",
    # Typography
    "text_primary":   "#dde3f0",
    "text_secondary": "#7b8aa0",
    "text_muted":     "#4a5568",
    # Accent palette
    "amber":          "#f59e0b",
    "amber_dim":      "rgba(245,158,11,0.12)",
    "coral":          "#e05252",
    "coral_dim":      "rgba(224,82,82,0.12)",
    "teal":           "#38bdf8",
    "teal_dim":       "rgba(56,189,248,0.10)",
    "green":          "#34d399",
    "green_dim":      "rgba(52,211,153,0.10)",
    "violet":         "#a78bfa",
    # Series colors
    "series_pm25":    "#f59e0b",
    "series_pm10":    "#38bdf8",
    "series_co":      "#a78bfa",
    # Transparent
    "tp":             "rgba(0,0,0,0)",
    # Fonts
    "font_display":   "'Syne','Chakra Petch','DM Sans',sans-serif",
    "font_mono":      "'JetBrains Mono','Fira Mono','Consolas',monospace",
    "font_body":      "'DM Sans','Outfit','Segoe UI',sans-serif",
}

# WHO air quality guideline thresholds (μg/m³)
THRESHOLDS = {"pm2_5": 15.0, "pm10": 45.0, "carbon_monoxide": 4000.0}

# AQI colour bands derived from PM2.5
AQI_BANDS = [
    (0,    12,    "Good",                    DS["green"],  DS["green_dim"]),
    (12,   35.4,  "Moderate",               DS["amber"],  DS["amber_dim"]),
    (35.4, 55.4,  "Unhealthy for Sensitive","#fb923c",    "rgba(251,146,60,0.12)"),
    (55.4, 150,   "Unhealthy",              DS["coral"],  DS["coral_dim"]),
    (150,  250,   "Very Unhealthy",         "#c084fc",    "rgba(192,132,252,0.12)"),
    (250,  9999,  "Hazardous",              "#be123c",    "rgba(190,18,60,0.12)"),
]


def aqi_band(pm25):
    """Return (label, color, bg_color) for a given PM2.5 value."""
    if pm25 is None:
        return "No Data", DS["text_muted"], DS["bg_card"]
    for lo, hi, label, color, bg in AQI_BANDS:
        if lo <= pm25 < hi:
            return label, color, bg
    return "Hazardous", "#be123c", "rgba(190,18,60,0.12)"


# ─────────────────────────────────────────────────────────────────────────────
#  §2  GLOBAL CSS
# ─────────────────────────────────────────────────────────────────────────────

st.markdown(f"""
<style>
  @import url('https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=DM+Sans:wght@300;400;500;600&family=JetBrains+Mono:wght@400;500&display=swap');

  html, body,
  [data-testid="stApp"],
  [data-testid="stAppViewContainer"],
  [data-testid="stMain"],
  [data-testid="stVerticalBlock"] {{
      background-color: {DS['bg_page']} !important;
      font-family: {DS['font_body']};
      color: {DS['text_primary']};
  }}

  [data-testid="stSidebar"],
  [data-testid="collapsedControl"] {{ display: none; }}

  .block-container {{
      padding: 0 1.5rem 2rem 1.5rem !important;
      max-width: 100% !important;
  }}

  iframe {{ border: none !important; }}

  /* ── Selectbox ── */
  [data-testid="stSelectbox"] > div > div {{
      background: {DS['bg_card']} !important;
      border: 1px solid {DS['border']} !important;
      border-radius: 6px !important;
      color: {DS['text_primary']} !important;
      font-family: {DS['font_body']};
      font-size: 0.85rem;
      min-height: 38px;
  }}
  [data-testid="stSelectbox"] label {{
      color: {DS['text_secondary']} !important;
      font-size: 0.7rem !important;
      letter-spacing: 0.1em;
      text-transform: uppercase;
      font-family: {DS['font_mono']};
  }}

  /* ── Radio as segmented control ── */
  [data-testid="stRadio"] > label {{
      color: {DS['text_secondary']} !important;
      font-size: 0.7rem !important;
      letter-spacing: 0.1em;
      text-transform: uppercase;
      font-family: {DS['font_mono']};
  }}
  [data-testid="stRadio"] div[role="radiogroup"] {{
      display: flex;
      flex-direction: row;
      gap: 0.25rem;
  }}
  [data-testid="stRadio"] label[data-baseweb="radio"] {{
      background: {DS['bg_card']};
      border: 1px solid {DS['border']};
      border-radius: 6px;
      padding: 0.35rem 0.9rem;
      font-size: 0.8rem !important;
      color: {DS['text_secondary']} !important;
      transition: all 0.15s;
      cursor: pointer;
  }}
  [data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) {{
      background: {DS['amber_dim']};
      border-color: {DS['amber']};
      color: {DS['amber']} !important;
  }}
  [data-testid="stRadio"] [data-testid="stMarkdownContainer"] {{ display: none; }}

  /* ── Button ── */
  [data-testid="stButton"] button {{
      background: {DS['bg_card']} !important;
      border: 1px solid {DS['border']} !important;
      color: {DS['text_secondary']} !important;
      border-radius: 6px !important;
      font-size: 0.8rem !important;
      padding: 0.35rem 1rem !important;
      font-family: {DS['font_mono']} !important;
      letter-spacing: 0.05em;
      transition: all 0.15s;
  }}
  [data-testid="stButton"] button:hover {{
      border-color: {DS['amber']} !important;
      color: {DS['amber']} !important;
  }}

  hr {{ border-color: {DS['border']} !important; margin: 0.6rem 0 !important; }}

  /* ── Expander ── */
  [data-testid="stExpander"] {{
      background: {DS['bg_card']} !important;
      border: 1px solid {DS['border']} !important;
      border-radius: 8px !important;
  }}
  [data-testid="stExpander"] summary {{
      color: {DS['text_secondary']} !important;
      font-size: 0.75rem !important;
      font-family: {DS['font_mono']} !important;
      letter-spacing: 0.08em;
      text-transform: uppercase;
  }}

  [data-testid="stDataFrame"] {{ border-radius: 8px; overflow: hidden; }}
  [data-testid="stSpinner"]   {{ color: {DS['amber']} !important; }}

  ::-webkit-scrollbar {{ width: 4px; height: 4px; }}
  ::-webkit-scrollbar-track {{ background: {DS['bg_page']}; }}
  ::-webkit-scrollbar-thumb {{ background: {DS['border']}; border-radius: 2px; }}
</style>
""", unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
#  §3  CITY REGISTRY
# ─────────────────────────────────────────────────────────────────────────────

CITIES = {
    "Baghdad, Iraq":     {"lat": 33.3406, "lon": 44.4009, "tz": "Asia/Baghdad"},
    "Basra, Iraq":       {"lat": 30.5085, "lon": 47.7804, "tz": "Asia/Baghdad"},
    "Erbil, Iraq":       {"lat": 36.1901, "lon": 44.0091, "tz": "Asia/Baghdad"},
    "Dubai, UAE":        {"lat": 25.2048, "lon": 55.2708, "tz": "Asia/Dubai"},
    "Cairo, Egypt":      {"lat": 30.0444, "lon": 31.2357, "tz": "Africa/Cairo"},
    "Tehran, Iran":      {"lat": 35.6892, "lon": 51.3890, "tz": "Asia/Tehran"},
    "Riyadh, KSA":       {"lat": 24.6877, "lon": 46.7219, "tz": "Asia/Riyadh"},
    "Karachi, Pakistan": {"lat": 24.8608, "lon": 67.0104, "tz": "Asia/Karachi"},
    "Istanbul, Turkey":  {"lat": 41.0082, "lon": 28.9784, "tz": "Europe/Istanbul"},
    "Delhi, India":      {"lat": 28.6139, "lon": 77.2090, "tz": "Asia/Kolkata"},
    "Beijing, China":    {"lat": 39.9042, "lon": 116.4074,"tz": "Asia/Shanghai"},
    "London, UK":        {"lat": 51.5074, "lon": -0.1278,  "tz": "Europe/London"},
    "New York, USA":     {"lat": 40.7128, "lon": -74.0060, "tz": "America/New_York"},
}

TIME_RANGES = {"Last 24 Hours": 1, "Last 3 Days": 3, "Last 7 Days": 7}


# ─────────────────────────────────────────────────────────────────────────────
#  §4  DATA LAYER
# ─────────────────────────────────────────────────────────────────────────────

@st.cache_data(ttl=1800, show_spinner=False)
def fetch_air_quality(lat: float, lon: float, tz: str) -> pd.DataFrame:
    """
    Always fetches 7 days max. Time-range filter slices in memory —
    switching from '7 Days' to '24h' never triggers a new API call.
    """
    end_dt   = datetime.utcnow().date()
    start_dt = end_dt - timedelta(days=7)

    url = "https://air-quality-api.open-meteo.com/v1/air-quality"
    params = {
        "latitude":   lat,
        "longitude":  lon,
        "hourly":     "pm2_5,pm10,carbon_monoxide",
        "start_date": str(start_dt),
        "end_date":   str(end_dt),
        "timezone":   tz,
    }

    try:
        r = requests.get(url, params=params, timeout=12)
        r.raise_for_status()
        raw = r.json()
    except Exception as exc:
        st.error(f"API error: {exc}")
        return pd.DataFrame()

    hourly = raw.get("hourly", {})
    if not hourly:
        return pd.DataFrame()

    df = pd.DataFrame({
        "time":            pd.to_datetime(hourly.get("time", [])),
        "pm2_5":           hourly.get("pm2_5", []),
        "pm10":            hourly.get("pm10", []),
        "carbon_monoxide": hourly.get("carbon_monoxide", []),
    })
    df.dropna(subset=["pm2_5", "pm10", "carbon_monoxide"], how="all", inplace=True)
    return df


def slice_df(df: pd.DataFrame, days: int) -> pd.DataFrame:
    if df.empty:
        return df
    cutoff = df["time"].max() - timedelta(days=days)
    return df[df["time"] >= cutoff].copy()


def latest_val(df: pd.DataFrame, col: str):
    s = df[col].dropna()
    return round(float(s.iloc[-1]), 1) if not s.empty else None


def prev_day_avg(df: pd.DataFrame, col: str):
    now  = df["time"].max()
    win  = df[(df["time"] >= now - timedelta(hours=48)) &
              (df["time"] <  now - timedelta(hours=24))]
    s = win[col].dropna()
    return round(float(s.mean()), 1) if not s.empty else None


def build_heatmap_matrix(df: pd.DataFrame, col: str):
    if df.empty:
        return np.zeros((7, 24)), list(range(24)), ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]
    d = df.copy()
    d["hour"]    = d["time"].dt.hour
    d["weekday"] = d["time"].dt.dayofweek
    pivot = d.groupby(["weekday","hour"])[col].mean().unstack(fill_value=0)
    pivot = pivot.reindex(index=range(7), columns=range(24), fill_value=0)
    return pivot.values, list(range(24)), ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]


# ─────────────────────────────────────────────────────────────────────────────
#  §5  PLOTLY CHART FACTORY
# ─────────────────────────────────────────────────────────────────────────────

_FONT = dict(family=DS["font_body"], color=DS["text_secondary"], size=11)


def _base_layout(title: str = "", height: int = 340) -> dict:
    return dict(
        paper_bgcolor = DS["tp"],
        plot_bgcolor  = DS["tp"],
        height        = height,
        margin        = dict(l=12, r=12, t=44, b=8),
        font          = _FONT,
        title = dict(
            text    = f"<b>{title}</b>",
            font    = dict(size=12, color=DS["text_secondary"],
                           family=DS["font_mono"]),
            x=0, xanchor="left", y=0.97,
        ),
        legend = dict(
            orientation = "h",
            x=0, y=1.08,
            bgcolor     = DS["tp"],
            font        = dict(size=10.5, color=DS["text_secondary"]),
        ),
        hoverlabel = dict(
            bgcolor     = DS["bg_card"],
            bordercolor = DS["border"],
            font        = dict(size=11, color=DS["text_primary"],
                               family=DS["font_mono"]),
            align="left",
        ),
        xaxis = dict(
            showgrid=False, zeroline=False, showline=False,
            tickfont=dict(size=9.5, color=DS["text_muted"]),
            tickcolor=DS["tp"],
        ),
        yaxis = dict(
            showgrid=True, gridcolor=DS["border_subtle"], gridwidth=1,
            zeroline=False, showline=False,
            tickfont=dict(size=9.5, color=DS["text_muted"]),
            tickcolor=DS["tp"],
        ),
    )


def chart_timeseries(df: pd.DataFrame, city: str) -> go.Figure:
    fig = go.Figure()
    if df.empty:
        return fig

    hx = "<b>%{x|%a %b %d · %H:%M}</b>"

    # PM2.5 – amber filled area
    fig.add_trace(go.Scatter(
        x=df["time"], y=df["pm2_5"], name="PM2.5",
        mode="lines",
        line=dict(color=DS["series_pm25"], width=2, shape="spline"),
        fill="tozeroy", fillcolor="rgba(245,158,11,0.07)",
        hovertemplate=hx+"<br><span style='color:#f59e0b'>●</span> PM2.5 · %{y:.1f} μg/m³<extra></extra>",
    ))

    # PM10 – teal filled area
    fig.add_trace(go.Scatter(
        x=df["time"], y=df["pm10"], name="PM10",
        mode="lines",
        line=dict(color=DS["series_pm10"], width=1.8, shape="spline"),
        fill="tozeroy", fillcolor="rgba(56,189,248,0.05)",
        hovertemplate=hx+"<br><span style='color:#38bdf8'>●</span> PM10  · %{y:.1f} μg/m³<extra></extra>",
    ))

    # WHO PM2.5 reference line
    fig.add_hline(
        y=THRESHOLDS["pm2_5"],
        line_dash="dot", line_color=DS["coral"], line_width=0.8,
        annotation_text=f"  WHO limit {THRESHOLDS['pm2_5']} μg/m³",
        annotation_font_size=9, annotation_font_color=DS["coral"],
        annotation_position="top left",
    )

    layout = _base_layout(
        f"PM2.5 & PM10 HOURLY CONCENTRATION  ·  {city.split(',')[0].upper()}",
        height=380,
    )
    layout.update({
        "hovermode": "x unified",
        "xaxis": {**layout["xaxis"],
                  "type": "date",
                  "tickformat": "%a %b %d\n%H:%M",
                  "nticks": 12,
                  "showspikes": True,
                  "spikecolor": DS["text_muted"],
                  "spikethickness": 1,
                  "spikedash": "dot"},
        "yaxis": {**layout["yaxis"],
                  "title": dict(text="μg/m³",
                                font=dict(size=9, color=DS["text_muted"]),
                                standoff=4),
                  "showspikes": True,
                  "spikecolor": DS["text_muted"],
                  "spikethickness": 1},
    })
    layout["margin"]["b"] = 40
    fig.update_layout(**layout)
    return fig


def chart_heatmap(df: pd.DataFrame, col: str, col_label: str) -> go.Figure:
    z, x_hours, y_days = build_heatmap_matrix(df, col)
    colorscale = [
        [0.0,  DS["bg_surface"]],
        [0.4,  "#2d3a5c"],
        [0.7,  "#8b3a3a"],
        [1.0,  DS["coral"]],
    ]
    fig = go.Figure(go.Heatmap(
        z=z,
        x=[f"{h:02d}:00" for h in x_hours],
        y=y_days,
        colorscale=colorscale,
        showscale=True,
        colorbar=dict(
            thickness=10, len=0.8,
            title=dict(text="μg/m³",
                       font=dict(size=9, color=DS["text_muted"]), side="right"),
            tickfont=dict(size=8, color=DS["text_muted"]),
            bgcolor=DS["tp"], bordercolor=DS["tp"],
        ),
        hovertemplate="<b>%{y} · %{x}</b><br>"+f"{col_label}: %{{z:.1f}} μg/m³<extra></extra>",
        xgap=2, ygap=2,
    ))
    layout = _base_layout(f"{col_label.upper()} — PEAK HOURS HEATMAP", height=290)
    layout["margin"] = dict(l=50, r=60, t=44, b=40)
    layout["xaxis"]["tickfont"] = dict(size=8, color=DS["text_muted"])
    layout["xaxis"]["tickangle"] = -45
    layout["yaxis"]["showgrid"] = False
    fig.update_layout(**layout)
    return fig


def chart_daily_bar(df: pd.DataFrame) -> go.Figure:
    if df.empty:
        return go.Figure()
    tmp = df.copy()
    tmp["date_str"] = tmp["time"].dt.strftime("%a %b %d")
    daily = (
        tmp.groupby("date_str", sort=False)[["pm2_5","pm10"]]
           .mean().reset_index()
    )
    daily.sort_values("pm2_5", ascending=True, inplace=True)

    colors = [aqi_band(v)[1] for v in daily["pm2_5"]]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=daily["date_str"], x=daily["pm2_5"],
        name="PM2.5", orientation="h",
        marker_color=colors, marker_line_width=0,
        hovertemplate="<b>%{y}</b><br>Avg PM2.5: %{x:.1f} μg/m³<extra></extra>",
    ))
    fig.add_trace(go.Bar(
        y=daily["date_str"], x=daily["pm10"],
        name="PM10", orientation="h",
        marker_color=DS["teal_dim"],
        marker_line=dict(color=DS["series_pm10"], width=0.8),
        hovertemplate="<b>%{y}</b><br>Avg PM10: %{x:.1f} μg/m³<extra></extra>",
    ))
    fig.add_vline(
        x=THRESHOLDS["pm2_5"],
        line_dash="dot", line_color=DS["coral"], line_width=0.8,
        annotation_text=f" WHO {THRESHOLDS['pm2_5']}",
        annotation_font_size=8, annotation_font_color=DS["coral"],
        annotation_position="top",
    )
    layout = _base_layout("DAILY AVERAGE — RANKED", height=290)
    layout["barmode"]  = "overlay"
    layout["margin"]   = dict(l=80, r=20, t=44, b=40)
    layout["xaxis"]["title"] = dict(text="μg/m³", font=dict(size=9), standoff=4)
    layout["yaxis"]["showgrid"] = False
    layout["yaxis"]["tickfont"] = dict(size=9.5, color=DS["text_secondary"])
    fig.update_layout(**layout)
    return fig


# ─────────────────────────────────────────────────────────────────────────────
#  §6  HTML COMPONENTS
# ─────────────────────────────────────────────────────────────────────────────

def render_ban(label, value, unit, delta, threshold, accent, accent_dim) -> str:
    val_str       = f"{value:.1f}" if value is not None else "—"
    threshold_pct = min(100, int((value or 0) / threshold * 100)) if value else 0
    bar_color     = DS["coral"] if (value or 0) > threshold else accent

    if delta is None:
        delta_html = f"<span style='color:{DS['text_muted']};font-size:0.75rem;'>Δ N/A</span>"
    else:
        arrow   = "▲" if delta >= 0 else "▼"
        d_color = DS["coral"] if delta > 0 else DS["green"]
        sign    = "+" if delta > 0 else ""
        delta_html = (
            f"<span style='color:{d_color};font-size:0.78rem;font-weight:600;'>"
            f"{arrow} {sign}{delta:.1f} {unit}</span>"
            f"<span style='color:{DS['text_muted']};font-size:0.7rem;'>&nbsp;vs yesterday</span>"
        )

    return f"""
    <div style="background:{DS['bg_card']};border:1px solid {DS['border']};
        border-top:3px solid {bar_color};border-radius:8px;
        padding:1rem 1.1rem 0.85rem;height:100%;box-sizing:border-box;">
      <p style="margin:0 0 0.15rem 0;font-size:0.65rem;letter-spacing:0.14em;
          text-transform:uppercase;color:{DS['text_muted']};font-family:{DS['font_mono']};"
      >{label}</p>
      <div style="display:flex;align-items:baseline;gap:0.35rem;margin-bottom:0.4rem;">
        <span style="font-size:2.1rem;font-weight:700;color:{DS['text_primary']};
            font-family:{DS['font_mono']};letter-spacing:-0.03em;line-height:1;"
        >{val_str}</span>
        <span style="font-size:0.8rem;color:{DS['text_muted']};font-family:{DS['font_mono']};"
        >{unit}</span>
      </div>
      <div style="margin-bottom:0.55rem;">{delta_html}</div>
      <div style="background:{DS['border']};border-radius:2px;height:3px;width:100%;margin-bottom:0.3rem;">
        <div style="background:{bar_color};height:3px;border-radius:2px;
            width:{threshold_pct}%;transition:width 0.6s ease;"></div>
      </div>
      <p style="margin:0;font-size:0.62rem;color:{DS['text_muted']};font-family:{DS['font_mono']};"
      >{threshold_pct}% of WHO limit ({threshold} {unit})</p>
    </div>"""


def render_aqi_card(pm25) -> str:
    label, color, bg = aqi_band(pm25)
    advice = {
        "Good":                    "Air quality is satisfactory. Enjoy outdoor activities.",
        "Moderate":                "Acceptable; unusually sensitive people should reduce exertion.",
        "Unhealthy for Sensitive": "Sensitive groups should reduce prolonged outdoor exertion.",
        "Unhealthy":               "Everyone may experience effects; sensitive groups serious effects.",
        "Very Unhealthy":          "Health alert — serious effects for the general population.",
        "Hazardous":               "Emergency conditions — everyone should avoid outdoor activity.",
        "No Data":                 "Awaiting current sensor reading.",
    }.get(label, "")

    return f"""
    <div style="background:{DS['bg_card']};border:1px solid {DS['border']};
        border-top:3px solid {color};border-radius:8px;
        padding:1rem 1.1rem 0.85rem;height:100%;box-sizing:border-box;">
      <p style="margin:0 0 0.15rem 0;font-size:0.65rem;letter-spacing:0.14em;
          text-transform:uppercase;color:{DS['text_muted']};font-family:{DS['font_mono']};"
      >AQI STATUS</p>
      <div style="display:inline-block;background:{bg};border:1px solid {color};
          border-radius:6px;padding:0.3rem 0.75rem;margin:0.35rem 0 0.5rem 0;">
        <span style="font-size:0.9rem;font-weight:700;color:{color};
            font-family:{DS['font_mono']};letter-spacing:0.02em;"
        >{label.upper()}</span>
      </div>
      <p style="margin:0;font-size:0.72rem;color:{DS['text_secondary']};line-height:1.45;"
      >{advice}</p>
    </div>"""


def section_label(text: str):
    st.markdown(
        f"<p style='font-size:0.62rem;letter-spacing:0.16em;text-transform:uppercase;"
        f"color:{DS['text_muted']};font-family:{DS['font_mono']};margin:0 0 0.3rem 0;'>"
        f"{text}</p>",
        unsafe_allow_html=True,
    )


def divider():
    st.markdown(
        f"<hr style='margin:0.5rem 0;border-color:{DS['border']};'>",
        unsafe_allow_html=True,
    )


# ─────────────────────────────────────────────────────────────────────────────
#  §7  HEADER BAR
# ─────────────────────────────────────────────────────────────────────────────

now_utc = datetime.utcnow().strftime("%Y-%m-%d  %H:%M UTC")

st.markdown(f"""
<div style="background:{DS['bg_surface']};border-bottom:1px solid {DS['border']};
    padding:0.65rem 0;margin:0 -1.5rem 0 -1.5rem;
    display:flex;align-items:center;gap:1rem;">
  <div style="padding-left:1.5rem;flex:1;">
    <p style="margin:0;font-size:0.6rem;letter-spacing:0.2em;text-transform:uppercase;
        color:{DS['text_muted']};font-family:{DS['font_mono']};"
    >ENVIRONMENTAL INTELLIGENCE PLATFORM</p>
    <h1 style="margin:0;font-size:1.25rem;font-weight:800;color:{DS['text_primary']};
        font-family:{DS['font_display']};letter-spacing:-0.01em;line-height:1.2;"
    >Air Quality BI Dashboard &nbsp;
      <span style="font-size:0.75rem;font-weight:400;color:{DS['amber']};
          font-family:{DS['font_mono']};letter-spacing:0.05em;"
      >● LIVE</span>
    </h1>
  </div>
  <div style="padding-right:1.5rem;text-align:right;">
    <p style="margin:0;font-size:0.65rem;color:{DS['text_muted']};font-family:{DS['font_mono']};"
    >Last refreshed</p>
    <p style="margin:0;font-size:0.75rem;color:{DS['text_secondary']};font-family:{DS['font_mono']};"
    >{now_utc}</p>
  </div>
</div>
""", unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
#  §8  GLOBAL FILTER BAR
# ─────────────────────────────────────────────────────────────────────────────

st.markdown("<div style='height:0.75rem'></div>", unsafe_allow_html=True)

fc1, fc2, fc3, fc4 = st.columns([2.2, 2.8, 1, 0.6])

with fc1:
    selected_city = st.selectbox(
        "SELECT CITY",
        options=list(CITIES.keys()),
        index=0,
    )

with fc2:
    time_label = st.radio(
        "TIME RANGE",
        options=list(TIME_RANGES.keys()),
        index=2,
        horizontal=True,
    )
    selected_days = TIME_RANGES[time_label]

with fc3:
    st.markdown("<div style='height:1.65rem'></div>", unsafe_allow_html=True)
    if st.button("↺  Refresh", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

with fc4:
    cc = CITIES[selected_city]
    st.markdown(f"""
    <div style="margin-top:1.6rem;background:{DS['bg_card']};border:1px solid {DS['border']};
        border-radius:6px;padding:0.3rem 0.6rem;font-family:{DS['font_mono']};
        font-size:0.65rem;color:{DS['text_muted']};text-align:center;line-height:1.6;">
      {cc['lat']:.2f}°N<br>{cc['lon']:.2f}°E
    </div>""", unsafe_allow_html=True)

divider()


# ─────────────────────────────────────────────────────────────────────────────
#  §9  DATA FETCH + SLICE
# ─────────────────────────────────────────────────────────────────────────────

city_cfg = CITIES[selected_city]

with st.spinner("Loading air quality data…"):
    df_full = fetch_air_quality(city_cfg["lat"], city_cfg["lon"], city_cfg["tz"])

df = slice_df(df_full, selected_days)


# ─────────────────────────────────────────────────────────────────────────────
#  §10  KPI BAN ROW
# ─────────────────────────────────────────────────────────────────────────────

cur_pm25 = latest_val(df, "pm2_5")
cur_pm10 = latest_val(df, "pm10")
cur_co   = latest_val(df, "carbon_monoxide")

def _delta(cur, col):
    p = prev_day_avg(df_full, col)
    return round(cur - p, 1) if (cur is not None and p is not None) else None

delta_pm25 = _delta(cur_pm25, "pm2_5")
delta_pm10 = _delta(cur_pm10, "pm10")
delta_co   = _delta(cur_co,   "carbon_monoxide")

ban1, ban2, ban3, ban4 = st.columns(4)

with ban1:
    st.markdown(render_ban(
        "PM2.5 — Fine Particles", cur_pm25, "μg/m³",
        delta_pm25, THRESHOLDS["pm2_5"],
        DS["amber"], DS["amber_dim"],
    ), unsafe_allow_html=True)

with ban2:
    st.markdown(render_ban(
        "PM10 — Coarse Particles", cur_pm10, "μg/m³",
        delta_pm10, THRESHOLDS["pm10"],
        DS["teal"], DS["teal_dim"],
    ), unsafe_allow_html=True)

with ban3:
    st.markdown(render_ban(
        "Carbon Monoxide", cur_co, "μg/m³",
        delta_co, THRESHOLDS["carbon_monoxide"],
        DS["violet"], "rgba(167,139,250,0.10)",
    ), unsafe_allow_html=True)

with ban4:
    st.markdown(render_aqi_card(cur_pm25), unsafe_allow_html=True)

st.markdown("<div style='height:0.85rem'></div>", unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
#  §11  MAIN SHEET — full-width time-series
# ─────────────────────────────────────────────────────────────────────────────

section_label(f"HOURLY TREND · {time_label.upper()}")

if not df.empty:
    st.plotly_chart(
        chart_timeseries(df, selected_city),
        use_container_width=True,
        config={"displayModeBar": False},
    )
else:
    st.warning("No data available for the selected range.")

divider()


# ─────────────────────────────────────────────────────────────────────────────
#  §12  ANALYTICAL SPLIT — 50/50 heatmap + ranked bar
# ─────────────────────────────────────────────────────────────────────────────

left_col, right_col = st.columns([1, 1], gap="medium")

with left_col:
    section_label("PM2.5 · HOUR OF DAY vs DAY OF WEEK")
    if not df.empty:
        st.plotly_chart(
            chart_heatmap(df, "pm2_5", "PM2.5"),
            use_container_width=True,
            config={"displayModeBar": False},
        )
    else:
        st.info("No data for heatmap.")

with right_col:
    section_label("DAILY AVERAGE · PM2.5 & PM10 RANKED")
    if not df.empty:
        st.plotly_chart(
            chart_daily_bar(df),
            use_container_width=True,
            config={"displayModeBar": False},
        )
    else:
        st.info("No data for bar chart.")


# ─────────────────────────────────────────────────────────────────────────────
#  §13  CO SPARKLINE ROW
# ─────────────────────────────────────────────────────────────────────────────

divider()
section_label("CARBON MONOXIDE TREND")

if not df.empty and not df["carbon_monoxide"].isna().all():
    co_s = df["carbon_monoxide"].dropna()

    fig_co = go.Figure()
    fig_co.add_trace(go.Scatter(
        x=df["time"], y=df["carbon_monoxide"],
        mode="lines",
        line=dict(color=DS["series_co"], width=1.6, shape="spline"),
        fill="tozeroy", fillcolor="rgba(167,139,250,0.07)",
        showlegend=False,
        hovertemplate="<b>%{x|%a %b %d · %H:%M}</b><br>CO: %{y:.0f} μg/m³<extra></extra>",
    ))

    co_layout = _base_layout("", height=130)
    co_layout["margin"] = dict(l=12, r=12, t=8, b=30)
    co_layout["xaxis"]["tickformat"] = "%b %d"
    co_layout["xaxis"]["nticks"] = 8
    co_layout["yaxis"]["title"]   = dict(text="μg/m³", font=dict(size=9), standoff=2)
    co_layout["yaxis"]["showgrid"] = False
    fig_co.update_layout(**co_layout)

    sc1, sc2, sc3, sc4 = st.columns([3, 1, 1, 1])
    with sc1:
        st.plotly_chart(fig_co, use_container_width=True,
                        config={"displayModeBar": False})

    for col_ref, label, val, hi in [
        (sc2, "PEAK", f"{co_s.max():.0f} μg/m³", True),
        (sc3, "MEAN", f"{co_s.mean():.0f} μg/m³", False),
        (sc4, "MIN",  f"{co_s.min():.0f} μg/m³",  False),
    ]:
        with col_ref:
            vcolor = DS["coral"] if hi else DS["text_secondary"]
            st.markdown(f"""
            <div style="background:{DS['bg_card']};border:1px solid {DS['border']};
                border-radius:8px;padding:0.7rem 0.75rem;margin-top:0.1rem;text-align:center;">
              <p style="margin:0;font-size:0.6rem;letter-spacing:0.12em;text-transform:uppercase;
                  color:{DS['text_muted']};font-family:{DS['font_mono']};">{label}</p>
              <p style="margin:0;font-size:1.15rem;font-weight:700;color:{vcolor};
                  font-family:{DS['font_mono']};">{val}</p>
            </div>""", unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
#  §14  WHO REFERENCE LEGEND
# ─────────────────────────────────────────────────────────────────────────────

divider()

_fm = DS["font_mono"]
_ts = DS["text_secondary"]
band_items = "".join([
    f"<span style='display:inline-flex;align-items:center;gap:0.35rem;"
    f"margin-right:1.2rem;font-size:0.68rem;color:{_ts};font-family:{_fm};'>"
    f"<span style='width:10px;height:10px;border-radius:50%;background:{color};"
    f"display:inline-block;'></span>{label}</span>"
    for _, _, label, color, _ in AQI_BANDS
])

st.markdown(f"""
<div style="background:{DS['bg_surface']};border:1px solid {DS['border']};
    border-radius:8px;padding:0.6rem 1rem;margin-top:0.2rem;">
  <span style="font-size:0.6rem;letter-spacing:0.15em;text-transform:uppercase;
      color:{DS['text_muted']};font-family:{DS['font_mono']};margin-right:1rem;"
  >PM2.5 AQI SCALE (μg/m³)</span>
  {band_items}
</div>""", unsafe_allow_html=True)

st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
#  §15  RAW DATA DRAWER
# ─────────────────────────────────────────────────────────────────────────────

with st.expander("▸  VIEW RAW HOURLY DATA TABLE", expanded=False):
    if not df.empty:
        disp = df.copy()
        disp["time"] = disp["time"].dt.strftime("%Y-%m-%d  %H:%M")
        disp.columns = ["Timestamp", "PM2.5 (μg/m³)", "PM10 (μg/m³)", "CO (μg/m³)"]
        st.dataframe(disp, use_container_width=True, hide_index=True, height=260)
    else:
        st.write("No data available.")


# ─────────────────────────────────────────────────────────────────────────────
#  §16  STATUS BAR
# ─────────────────────────────────────────────────────────────────────────────

row_count  = len(df) if not df.empty else 0
time_span  = ""
if not df.empty:
    t0 = df["time"].min().strftime("%b %d  %H:%M")
    t1 = df["time"].max().strftime("%b %d  %H:%M")
    time_span = f"{t0} → {t1}"

aqi_label, aqi_color, _ = (
    aqi_band(cur_pm25) if cur_pm25 is not None
    else ("No Data", DS["text_muted"], "")
)

st.markdown(f"""
<div style="background:{DS['bg_surface']};border-top:1px solid {DS['border']};
    margin:0.8rem -1.5rem 0 -1.5rem;padding:0.4rem 1.5rem;
    display:flex;justify-content:space-between;align-items:center;">
  <span style="font-size:0.65rem;color:{DS['text_muted']};font-family:{DS['font_mono']};">
    {row_count:,} rows &nbsp;·&nbsp; {time_span}
  </span>
  <span style="font-size:0.65rem;color:{aqi_color};font-family:{DS['font_mono']};font-weight:600;">
    {aqi_label.upper()}
  </span>
  <span style="font-size:0.65rem;color:{DS['text_muted']};font-family:{DS['font_mono']};">
    Source: Open-Meteo Air Quality API &nbsp;·&nbsp; WHO Guidelines 2021 &nbsp;·&nbsp; Cache TTL 30 min
  </span>
</div>
""", unsafe_allow_html=True)
