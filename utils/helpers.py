"""Streamlit UI helpers: theme, cards, formatting, CSV download, shared widgets."""
from __future__ import annotations

import html
import io

import pandas as pd
import streamlit as st

from database import db
from utils import calculations as calc

TEAL = "#2DD4BF"
GREEN = "#34D399"
AMBER = "#FBBF24"
RED = "#FB7185"
INK = "#E5E7EB"

CSS = """
:root { color-scheme: dark; }
.block-container {padding-top: 2rem; padding-bottom: 3rem; max-width: 1440px;}
[data-testid="stAppViewContainer"] {background: radial-gradient(ellipse at top left, rgba(45,212,191,.08), transparent 38%), #0B1220;}
[data-testid="stHeader"] {background: rgba(11,18,32,.82);}
[data-testid="stSidebar"] {background: linear-gradient(180deg, #111C2E 0%, #0D1727 100%); border-right: 1px solid #263449;}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {color: #CBD5E1;}
[data-testid="stSidebarNav"] {padding-top: .7rem;}
[data-testid="stSidebarNav"] a {border-radius: 10px; margin: 2px 7px;}
[data-testid="stSidebarNav"] a:hover {background: #1D2B40;}
.sw-hero {background: linear-gradient(120deg, #0F766E 0%, #115E59 48%, #164E63 100%); color: #F8FAFC;
  border: 1px solid rgba(94,234,212,.22); border-radius: 20px; padding: 1.45rem 1.65rem; margin-bottom: 1.35rem;
  box-shadow: 0 12px 32px rgba(0,0,0,.20);}
.sw-hero h1 {color: #F8FAFC; margin: 0; padding: 0; font-size: 1.75rem; line-height: 1.25;}
.sw-hero p {color: #D1FAF5; margin: .38rem 0 0; opacity: .96; font-size: 1rem;}
.sw-card {background: linear-gradient(145deg, #172438, #121E30); border: 1px solid #293B52; border-top: 3px solid #2DD4BF;
  border-radius: 16px; padding: 1rem 1.1rem; box-shadow: 0 8px 22px rgba(0,0,0,.16); min-height: 6.7rem; margin-bottom: .65rem;}
.sw-card.green {border-top-color: #34D399;} .sw-card.amber {border-top-color: #FBBF24;}
.sw-card.red {border-top-color: #FB7185;}
.sw-label {font-size: .73rem; color: #9FB2C8; text-transform: uppercase; letter-spacing: .07em; font-weight: 700;}
.sw-value {font-size: clamp(1.05rem, 1.5vw, 1.55rem); font-weight: 750; color: #F8FAFC; line-height: 1.35; white-space: nowrap;}
.sw-sub {font-size: .8rem; color: #9FB2C8;}
.sw-feature {background: linear-gradient(145deg, #172438, #121E30); border: 1px solid #293B52; border-radius: 16px;
  padding: 1.1rem 1.15rem; height: 100%; box-shadow: 0 7px 18px rgba(0,0,0,.12); color: #B9C7D8;}
.sw-feature b {color: #F1F5F9;}
.sw-empty {background: #111F32; border: 1px dashed #3B536D; border-radius: 16px; padding: 1.4rem;
  text-align: center; color: #B9C7D8; margin: .5rem 0 1rem;}
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] button {
  border-radius: 11px; font-weight: 650; border: 1px solid #36516A; transition: all .18s ease;}
.stButton > button[kind="primary"], [data-testid="stFormSubmitButton"] button[kind="primary"] {
  background: linear-gradient(100deg, #0F766E, #0D9488); color: #F8FAFC; border: 0;}
.stButton > button:hover, .stDownloadButton > button:hover {border-color: #2DD4BF; transform: translateY(-1px);}
[data-testid="stTabs"] button[role="tab"] {font-weight: 650;}
[data-testid="stDataFrame"] {border: 1px solid #293B52; border-radius: 12px; overflow: hidden;}
[data-testid="stMetric"] {background: #172438; border: 1px solid #293B52; padding: .8rem; border-radius: 13px;}
[data-testid="stAlert"] {border-radius: 12px;}
hr {border-color: #293B52;}
@media (max-width: 640px) {
  .block-container {padding: 3.5rem .8rem 2.5rem;}
  .sw-hero {padding: 1rem 1.1rem;} .sw-hero h1 {font-size: 1.35rem;}
}
"""


def inject_css() -> None:
    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)


# ---- Layout pieces ---------------------------------------------------------
def page_header(title: str, subtitle: str = "", icon: str = "") -> None:
    sub = f"<p>{html.escape(subtitle)}</p>" if subtitle else ""
    st.markdown(f'<div class="sw-hero"><h1>{html.escape((icon + " " + title).strip())}</h1>{sub}</div>',
                unsafe_allow_html=True)


def kpi_card(label: str, value: str, sub: str = "", tone: str = "teal", icon: str = "") -> None:
    st.markdown(
        f'<div class="sw-card {tone}"><div class="sw-label">{html.escape((icon + " " + label).strip())}</div>'
        f'<div class="sw-value">{html.escape(value)}</div><div class="sw-sub">{html.escape(sub) or "&nbsp;"}</div></div>',
        unsafe_allow_html=True)


def empty_state(message: str) -> None:
    st.markdown(f'<div class="sw-empty">{html.escape(message)}</div>', unsafe_allow_html=True)


def feature_card(title: str, text: str) -> None:
    st.markdown(f'<div class="sw-feature"><b>{html.escape(title)}</b><br>{html.escape(text)}</div>',
                unsafe_allow_html=True)


# ---- Messages --------------------------------------------------------------
def flash(kind: str, message: str) -> None:
    """Queue a message to show on the next page run (survives st.rerun())."""
    st.session_state.setdefault("_flash", []).append((kind, message))


def show_flash() -> None:
    for kind, message in st.session_state.pop("_flash", []):
        {"success": st.success, "error": st.error, "warning": st.warning}.get(kind, st.info)(message)


def show_alert(level: str, message: str) -> None:
    {"error": st.error, "warning": st.warning, "success": st.success}.get(level, st.info)(message)


# ---- Data helpers ----------------------------------------------------------
def require_profile() -> dict:
    profile = db.get_profile()
    if not profile:
        st.warning("Please set up your business first (open the app's start page).")
        st.stop()
    return profile


def money(value: float, currency: str = "PKR", decimals: int = 0) -> str:
    """Format an amount. A non-breaking space keeps 'PKR' and the number on one line."""
    if abs(value) >= 10_000_000:  # keep very large totals readable on small cards
        return f"{currency}\u00a0{value / 1_000_000:,.1f}M"
    return f"{currency}\u00a0{value:,.{decimals}f}"


def _csv_safe(value):
    """Stop spreadsheet apps from running text such as =SUM(...) as a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "@", "-") and not _is_number(value):
        return "'" + value
    return value


def _is_number(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False


def df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    """UTF-8 with BOM so Excel shows Urdu and symbols correctly."""
    safe = df.copy()
    for col in safe.columns:
        if safe[col].dtype == object or pd.api.types.is_string_dtype(safe[col]):
            safe[col] = safe[col].map(_csv_safe)
    buffer = io.StringIO()
    safe.to_csv(buffer, index=False)
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def date_filter(key: str, default: str = "Last 30 days", presets: list[str] | None = None):
    """Period picker. Returns (date_from, date_to, label) where dates are 'YYYY-MM-DD' or None."""
    presets = presets or calc.PRESETS
    c1, c2 = st.columns([1, 2])
    choice = c1.selectbox("Period", presets + ["Custom range"], index=presets.index(default), key=f"{key}_period")
    if choice == "Custom range":
        today = calc.today()
        picked = c2.date_input("Choose dates", value=(today - pd.Timedelta(days=29), today),
                               max_value=today, key=f"{key}_range")
        if not (isinstance(picked, (tuple, list)) and len(picked) == 2):
            c2.info("Pick both a start and an end date.")
            st.stop()
        start, end = picked
        return start.isoformat(), end.isoformat(), f"{start:%d %b %Y} to {end:%d %b %Y}"
    start, end = calc.preset_range(choice)
    if start is None:
        return None, None, "All time"
    return start.isoformat(), end.isoformat(), choice


# ---- Charts ----------------------------------------------------------------
def style_fig(fig, height: int = 340):
    fig.update_layout(
        template="plotly_dark", height=height, margin=dict(l=8, r=8, t=36, b=8),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        font=dict(family="Inter, Segoe UI, sans-serif", color=INK),
        colorway=[TEAL, GREEN, AMBER, "#3B82A0", RED], hovermode="x unified",
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#26364A", zeroline=True, zerolinecolor="#3B5068")
    return fig
