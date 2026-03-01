# dashboard/app.py
"""
Streamlit real-time dashboard for the SAP Alert Intelligence Agent.

Run with:
    streamlit run dashboard/app.py

The dashboard reads alert history from the SQLite database produced by main.py
and auto-refreshes every 30 seconds.
"""
import sqlite3
import sys
import time
from pathlib import Path

import pandas as pd
import streamlit as st

# ── Path setup so we can import from the project root ─────────────────────────
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

DB_PATH   = ROOT / "data" / "alert_db.sqlite"
REFRESH_S = 30   # Auto-refresh interval


# ── Priority colour helpers ────────────────────────────────────────────────────
PRIORITY_COLOR = {
    "CRITICAL": "#FF4B4B",
    "HIGH":     "#FF8C00",
    "MEDIUM":   "#FFD700",
    "LOW":      "#00C853",
    "SKIP":     "#888888",
}

PRIORITY_EMOJI = {
    "CRITICAL": "🚨",
    "HIGH":     "🟠",
    "MEDIUM":   "🟡",
    "LOW":      "🟢",
    "SKIP":     "⚪",
}


def load_alerts(limit: int = 500) -> pd.DataFrame:
    if not DB_PATH.exists():
        return pd.DataFrame()
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query(
        f"SELECT * FROM alerts ORDER BY processed_at DESC LIMIT {limit}",
        conn,
    )
    conn.close()
    return df


def metric_card(label: str, value: int, color: str):
    st.markdown(
        f"""
        <div style="background:{color}22;border-left:4px solid {color};
                    padding:12px 16px;border-radius:6px;margin-bottom:8px;">
            <div style="font-size:28px;font-weight:700;color:{color};">{value}</div>
            <div style="font-size:13px;color:#888;">{label}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_row(row: pd.Series):
    color = PRIORITY_COLOR.get(row["priority"], "#888")
    emoji = PRIORITY_EMOJI.get(row["priority"], "")
    sla   = "⏰" if row.get("sla_risk") else ""
    st.markdown(
        f"""
        <div style="background:#1a1a2e;border-left:4px solid {color};
                    padding:10px 14px;border-radius:6px;margin-bottom:6px;">
            <div style="font-size:14px;font-weight:600;color:#fff;">
                {emoji} {row['subject'][:90]} {sla}
            </div>
            <div style="font-size:12px;color:#aaa;margin-top:2px;">
                <b>Category:</b> {row['category']} &nbsp;|&nbsp;
                <b>From:</b> {row['sender']} &nbsp;|&nbsp;
                <b>Time:</b> {row['processed_at']}
            </div>
            <div style="font-size:12px;color:#4CAF50;margin-top:4px;">
                ➜ {row['action']}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ── Page layout ───────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="SAP Alert Dashboard",
    page_icon="📧",
    layout="wide",
)

st.title("📧 SAP Alert Intelligence Dashboard")

df = load_alerts()

if df.empty:
    st.info("No alerts recorded yet. Start main.py to begin processing emails.")
    st.stop()

# ── Summary metrics ───────────────────────────────────────────────────────────
st.subheader("Summary")
col1, col2, col3, col4, col5 = st.columns(5)
counts = df["priority"].value_counts()

with col1:
    metric_card("Critical", int(counts.get("CRITICAL", 0)), PRIORITY_COLOR["CRITICAL"])
with col2:
    metric_card("High", int(counts.get("HIGH", 0)), PRIORITY_COLOR["HIGH"])
with col3:
    metric_card("Medium", int(counts.get("MEDIUM", 0)), PRIORITY_COLOR["MEDIUM"])
with col4:
    metric_card("Low", int(counts.get("LOW", 0)), PRIORITY_COLOR["LOW"])
with col5:
    metric_card("Auto-archived", int(counts.get("SKIP", 0)), PRIORITY_COLOR["SKIP"])

st.divider()

# ── Filters ───────────────────────────────────────────────────────────────────
col_f1, col_f2, col_f3 = st.columns([2, 2, 1])

with col_f1:
    selected_priorities = st.multiselect(
        "Filter by Priority",
        options=["CRITICAL", "HIGH", "MEDIUM", "LOW", "SKIP"],
        default=["CRITICAL", "HIGH"],
    )

with col_f2:
    categories = sorted(df["category"].dropna().unique().tolist())
    selected_cats = st.multiselect("Filter by Category", options=categories, default=[])

with col_f3:
    show_sla_only = st.checkbox("SLA Risk only", value=False)

filtered = df.copy()
if selected_priorities:
    filtered = filtered[filtered["priority"].isin(selected_priorities)]
if selected_cats:
    filtered = filtered[filtered["category"].isin(selected_cats)]
if show_sla_only:
    filtered = filtered[filtered["sla_risk"] == 1]

# ── Alert timeline chart ──────────────────────────────────────────────────────
st.subheader(f"Alert Feed ({len(filtered)} alerts)")

if not filtered.empty:
    # Timeline chart using processed_at
    chart_df = df.copy()
    chart_df["hour"] = pd.to_datetime(
        chart_df["processed_at"], errors="coerce"
    ).dt.floor("h")
    hourly = chart_df.groupby(["hour", "priority"]).size().unstack(fill_value=0)
    if not hourly.empty:
        st.bar_chart(hourly)

    st.divider()
    for _, row in filtered.head(100).iterrows():
        render_row(row)
else:
    st.info("No alerts match the current filters.")

# ── Auto-refresh ──────────────────────────────────────────────────────────────
st.caption(f"Auto-refreshes every {REFRESH_S}s — last loaded at {time.strftime('%H:%M:%S')}")
time.sleep(REFRESH_S)
st.rerun()
