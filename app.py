

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from sqlalchemy import create_engine, text

# ──────────────────────────────────────────────────────────────────────────────
# Page config & theme
# ──────────────────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Solar Plant Analytics",
    page_icon="☀️",
    layout="wide",
    initial_sidebar_state="expanded",
)

COLORS = {
    "actual": "#F59E0B",      # amber
    "expected": "#3B82F6",    # blue
    "low": "#EF4444",         # red
    "ok": "#10B981",          # green
    "watch": "#F97316",       # orange
    "irradiation": "#FBBF24",
    "temperature": "#EC4899",
    "module_temp": "#8B5CF6",
    "muted": "#94A3B8",
}

st.markdown(
    """
    <style>
    .block-container {padding-top: 1.6rem; padding-bottom: 2rem;}

    .hero {
        background: linear-gradient(120deg, #F59E0B 0%, #F97316 40%, #1E3A8A 100%);
        border-radius: 18px; padding: 26px 32px; color: #fff; margin-bottom: 1.2rem;
        box-shadow: 0 8px 24px rgba(30, 58, 138, 0.25);
    }
    .hero h1 {color: #fff; font-size: 2.0rem; margin: 0 0 4px 0; padding: 0;}
    .hero p  {color: rgba(255,255,255,0.92); margin: 0; font-size: 1.0rem;}
    .hero .chips {margin-top: 12px;}
    .hero .chip {
        display: inline-block; background: rgba(255,255,255,0.18);
        border: 1px solid rgba(255,255,255,0.35); border-radius: 999px;
        padding: 3px 12px; margin: 4px 6px 0 0; font-size: 0.82rem;
    }

    [data-testid="stMetric"] {
        background: rgba(148, 163, 184, 0.08);
        border: 1px solid rgba(148, 163, 184, 0.25);
        border-radius: 14px; padding: 14px 16px;
    }
    [data-testid="stMetricLabel"] p {font-size: 0.85rem; opacity: 0.8;}
    [data-testid="stMetricValue"] {font-size: 1.6rem;}

    .status {
        border-radius: 14px; padding: 14px 18px; font-weight: 600;
        margin-bottom: 0.6rem; border: 1px solid;
    }
    .status.good  {background: rgba(16,185,129,0.12); border-color: rgba(16,185,129,0.5);}
    .status.watch {background: rgba(249,115,22,0.12); border-color: rgba(249,115,22,0.5);}
    .status.bad   {background: rgba(239,68,68,0.12);  border-color: rgba(239,68,68,0.5);}
    .status small {font-weight: 400; opacity: 0.85;}

    .section-note {opacity: 0.75; font-size: 0.9rem; margin-top: -0.4rem; margin-bottom: 0.6rem;}

    .stTabs [data-baseweb="tab-list"] {gap: 6px;}
    .stTabs [data-baseweb="tab"] {
        border-radius: 10px 10px 0 0; padding: 8px 16px;
        background: rgba(148, 163, 184, 0.08);
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────
def fmt(x, decimals=0, suffix=""):
    """Format a number, returning an em dash for missing values."""
    if x is None or (isinstance(x, float) and (np.isnan(x) or np.isinf(x))):
        return "—"
    return f"{x:,.{decimals}f}{suffix}"


def to_bool(series: pd.Series) -> pd.Series:
    """Coerce bool-like columns coming from the database (bool / 0-1 / 't'-'f')."""
    if series.dtype == bool:
        return series
    return (
        series.astype(str).str.strip().str.lower()
        .isin(["true", "t", "1", "1.0", "yes", "y"])
    )


def style_fig(fig, height=380, hover="x unified", legend=True):
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=10, t=56, b=10),
        hovermode=hover,
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, Segoe UI, sans-serif", size=13),
        title=dict(font=dict(size=16)),
        showlegend=legend,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, title=None),
    )
    fig.update_xaxes(showgrid=False, zeroline=False)
    fig.update_yaxes(gridcolor="rgba(148,163,184,0.2)", zeroline=False)
    return fig


def infer_interval_hours(df: pd.DataFrame) -> float:
    """Median spacing between readings of the same inverter, in hours (default 15 min)."""
    diffs = df.sort_values("DATE_TIME").groupby("SOURCE_KEY")["DATE_TIME"].diff().dropna()
    if diffs.empty:
        return 0.25
    hours = diffs.median().total_seconds() / 3600
    return hours if hours > 0 else 0.25


# ──────────────────────────────────────────────────────────────────────────────
# Data loading
# ──────────────────────────────────────────────────────────────────────────────
@st.cache_resource
def get_engine():
    url = st.secrets["DATABASE_URL"]
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            url = url.replace(prefix, "postgresql+psycopg://", 1)
            break
    return create_engine(url, pool_pre_ping=True)


@st.cache_data(ttl=300, show_spinner="Loading solar readings from Neon…")
def load_data() -> pd.DataFrame:
    with get_engine().connect() as conn:
        df = pd.read_sql(text("SELECT * FROM solar_readings"), conn)

    df["DATE_TIME"] = pd.to_datetime(df["DATE_TIME"])

    numeric_cols = [
        "AC_POWER", "DC_POWER", "expected_power", "IRRADIATION",
        "AMBIENT_TEMPERATURE", "MODULE_TEMPERATURE", "performance_ratio",
    ]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df["performance_ratio"] = df["performance_ratio"].replace([np.inf, -np.inf], np.nan)

    # Flags: use stored columns, derive if they are missing
    if "missing_power" not in df.columns:
        df["missing_power"] = df["AC_POWER"].isna()
    if "missing_weather" not in df.columns:
        df["missing_weather"] = df["IRRADIATION"].isna() | df["AMBIENT_TEMPERATURE"].isna()
    if "underperforming" not in df.columns:
        df["underperforming"] = df["performance_ratio"] < 0.8

    for col in ["underperforming", "missing_power", "missing_weather"]:
        df[col] = to_bool(df[col])

    df = df.dropna(subset=["DATE_TIME", "SOURCE_KEY"])
    return df.sort_values(["SOURCE_KEY", "DATE_TIME"]).reset_index(drop=True)


try:
    df_all = load_data()
except Exception as exc:  # noqa: BLE001
    st.error("❌ Database connection failed. Check the `DATABASE_URL` secret / Neon credentials.")
    with st.expander("Technical details"):
        st.code(f"{type(exc).__name__}: {exc}")
    st.stop()

if df_all.empty:
    st.warning("The `solar_readings` table is empty.")
    st.stop()

INTERVAL_H = infer_interval_hours(df_all)
HAS_DC = "DC_POWER" in df_all.columns and df_all["DC_POWER"].notna().any()
HAS_MODULE_T = "MODULE_TEMPERATURE" in df_all.columns and df_all["MODULE_TEMPERATURE"].notna().any()

inverter_ids = sorted(df_all["SOURCE_KEY"].dropna().unique())
inverter_names = {inv_id: f"Inverter {i + 1}" for i, inv_id in enumerate(inverter_ids)}
df_all["INVERTER"] = df_all["SOURCE_KEY"].map(inverter_names)

# ──────────────────────────────────────────────────────────────────────────────
# Sidebar
# ──────────────────────────────────────────────────────────────────────────────
ALL = "__ALL__"

with st.sidebar:
    st.markdown("## ☀️ Dashboard Filters")

    selected_inverter = st.selectbox(
        "Inverter",
        [ALL] + inverter_ids,
        format_func=lambda x: "🏭 Whole plant (all inverters)" if x == ALL else f"🔌 {inverter_names[x]}",
        help="Pick one inverter, or view the plant as a whole (power summed across inverters).",
    )

    min_date = df_all["DATE_TIME"].min().date()
    max_date = df_all["DATE_TIME"].max().date()
    date_range = st.date_input(
        "Date range",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date,
    )
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        start_date, end_date = date_range
    elif isinstance(date_range, (list, tuple)) and len(date_range) == 1:
        start_date = end_date = date_range[0]
    else:
        start_date = end_date = date_range

    st.markdown("### ⚙️ Detection settings")
    use_stored_flags = st.toggle(
        "Use flags stored in database",
        value=True,
        help="On: uses the `underperforming` column from the pipeline (80% rule). "
             "Off: recomputes flags with the threshold below.",
    )
    threshold = st.slider(
        "Performance-ratio threshold",
        min_value=0.50, max_value=0.95, value=0.80, step=0.05,
        disabled=use_stored_flags,
        help="A daylight reading is 'low output' when Actual / Expected falls below this value.",
    )
    if use_stored_flags:
        threshold = 0.80

    st.markdown("---")
    if st.button("🔄 Refresh data", width="stretch"):
        st.cache_data.clear()
        st.rerun()

    st.caption(
        f"**{len(df_all):,}** readings · **{len(inverter_ids)}** inverters  \n"
        f"Reading interval ≈ **{INTERVAL_H * 60:.0f} min**  \n"
        f"Data: {min_date:%d %b %Y} → {max_date:%d %b %Y}"
    )

# ──────────────────────────────────────────────────────────────────────────────
# Flags & filtering
# ──────────────────────────────────────────────────────────────────────────────
# Daylight = expected output is meaningfully above zero (avoids noisy dawn/dusk ratios)
exp_ref = df_all["expected_power"].quantile(0.99)
daylight_cut = 0.02 * exp_ref if pd.notna(exp_ref) and exp_ref > 0 else 0
df_all["daylight"] = df_all["expected_power"] > daylight_cut

if use_stored_flags:
    df_all["low"] = df_all["underperforming"]
else:
    df_all["low"] = (
        df_all["daylight"]
        & df_all["AC_POWER"].notna()
        & (df_all["performance_ratio"] < threshold)
    )

in_dates = (df_all["DATE_TIME"].dt.date >= start_date) & (df_all["DATE_TIME"].dt.date <= end_date)
df_dates = df_all[in_dates].copy()  # all inverters, selected dates (used for comparisons)

if selected_inverter == ALL:
    data = df_dates.copy()
    view_label = "Whole plant"
else:
    data = df_dates[df_dates["SOURCE_KEY"] == selected_inverter].copy()
    view_label = inverter_names[selected_inverter]

if data.empty:
    st.warning("No data available for the selected inverter and dates.")
    st.stop()

single = selected_inverter != ALL

# Time series view (one row per timestamp; summed across inverters for the plant view)
g = data.groupby("DATE_TIME")
ts = pd.DataFrame({
    "AC_POWER": g["AC_POWER"].sum(min_count=1),
    "expected_power": g["expected_power"].sum(min_count=1),
    "IRRADIATION": g["IRRADIATION"].mean(),
    "AMBIENT_TEMPERATURE": g["AMBIENT_TEMPERATURE"].mean(),
    "low_count": g["low"].sum(),
    "daylight": g["daylight"].any(),
})
if HAS_DC:
    ts["DC_POWER"] = g["DC_POWER"].sum(min_count=1)
if HAS_MODULE_T:
    ts["MODULE_TEMPERATURE"] = g["MODULE_TEMPERATURE"].mean()
ts = ts.reset_index()

if single:
    ts["performance_ratio"] = g["performance_ratio"].mean().values
    ts["low"] = ts["low_count"] > 0
else:
    ts["performance_ratio"] = np.where(
        ts["expected_power"] > 0, ts["AC_POWER"] / ts["expected_power"], np.nan
    )
    ts["low"] = ts["daylight"] & (ts["performance_ratio"] < threshold)

ts["gap"] = (ts["expected_power"] - ts["AC_POWER"]).clip(lower=0)
ts["date"] = ts["DATE_TIME"].dt.date
ts["hour"] = ts["DATE_TIME"].dt.hour

# ──────────────────────────────────────────────────────────────────────────────
# Core KPIs
# ──────────────────────────────────────────────────────────────────────────────
total_readings = len(data)
daylight_readings = int(data["daylight"].sum())
low_output = int(data["low"].sum())
missing_power = int(data["missing_power"].sum())
missing_weather = int(data["missing_weather"].sum())

valid = data["AC_POWER"].notna() & data["expected_power"].notna()
energy_actual = data.loc[valid, "AC_POWER"].sum() * INTERVAL_H
energy_expected = data.loc[valid, "expected_power"].sum() * INTERVAL_H
energy_lost = (data.loc[valid, "expected_power"] - data.loc[valid, "AC_POWER"]).clip(lower=0).sum() * INTERVAL_H
overall_pr = energy_actual / energy_expected if energy_expected > 0 else np.nan
energy_gap_pct = (energy_actual / energy_expected - 1) * 100 if energy_expected > 0 else np.nan
low_pct = low_output / daylight_readings * 100 if daylight_readings else 0
completeness = (1 - (data["missing_power"] | data["missing_weather"]).mean()) * 100

peak_idx = ts["AC_POWER"].idxmax() if ts["AC_POWER"].notna().any() else None
peak_power = ts.loc[peak_idx, "AC_POWER"] if peak_idx is not None else np.nan
peak_time = ts.loc[peak_idx, "DATE_TIME"] if peak_idx is not None else None

# ──────────────────────────────────────────────────────────────────────────────
# Header
# ──────────────────────────────────────────────────────────────────────────────
flag_mode = "Stored pipeline flags" if use_stored_flags else f"Custom threshold {threshold:.0%}"
st.markdown(
    f"""
    <div class="hero">
        <h1>☀️ Solar Plant Underperformance Investigation</h1>
        <p>Monitoring actual vs. expected generation, weather conditions and data quality.</p>
        <div class="chips">
            <span class="chip">📍 {view_label}</span>
            <span class="chip">📅 {start_date:%d %b %Y} → {end_date:%d %b %Y}</span>
            <span class="chip">🎯 {flag_mode}</span>
            <span class="chip">⏱️ {INTERVAL_H * 60:.0f}-min readings</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# Health banner
if np.isnan(overall_pr):
    status_cls, status_txt = "watch", "⚪ Not enough data to rate performance"
elif overall_pr < threshold:
    status_cls, status_txt = "bad", f"🔴 Underperforming — overall performance ratio {overall_pr:.1%}"
elif overall_pr < max(0.90, threshold):
    status_cls, status_txt = "watch", f"🟠 Needs watching — overall performance ratio {overall_pr:.1%}"
else:
    status_cls, status_txt = "good", f"🟢 Healthy — overall performance ratio {overall_pr:.1%}"

st.markdown(
    f'<div class="status {status_cls}">{status_txt} '
    f'<small>· {low_output:,} low-output readings ({low_pct:.1f}% of daylight readings) · '
    f'≈{fmt(energy_lost)} kWh below expectation</small></div>',
    unsafe_allow_html=True,
)

# KPI row 1 — performance
k1, k2, k3, k4 = st.columns(4)
k1.metric(
    "⚡ Energy generated (est.)", f"{fmt(energy_actual)} kWh",
    delta=f"{energy_gap_pct:+.1f}% vs expected" if not np.isnan(energy_gap_pct) else None,
    help="Sum of AC power × reading interval, assuming AC_POWER is in kW.",
)
k2.metric(
    "🎯 Performance ratio", fmt(overall_pr * 100, 1, "%"),
    delta=f"{(overall_pr - threshold) * 100:+.1f} pts vs {threshold:.0%} threshold" if not np.isnan(overall_pr) else None,
    help="Energy-weighted: total actual energy ÷ total expected energy.",
)
k3.metric(
    "⚠️ Low-output readings", f"{low_output:,}",
    delta=f"{low_pct:.1f}% of daylight", delta_color="inverse",
)
k4.metric(
    "📉 Energy shortfall", f"{fmt(energy_lost)} kWh",
    delta=f"{energy_lost / energy_expected * 100:.1f}% of expected" if energy_expected > 0 else None,
    delta_color="inverse",
    help="Sum of (expected − actual) wherever actual was below expected.",
)

# KPI row 2 — data
k5, k6, k7, k8 = st.columns(4)
k5.metric("📊 Total readings", f"{total_readings:,}", help=f"{daylight_readings:,} in daylight")
k6.metric(
    "🔋 Peak AC power", f"{fmt(peak_power, 1)} kW",
    delta=f"{peak_time:%d %b, %H:%M}" if peak_time is not None else None, delta_color="off",
)
k7.metric("🔌 Missing power", f"{missing_power:,}", delta=f"{missing_power / total_readings:.1%} of readings",
          delta_color="inverse" if missing_power else "off")
k8.metric("🌦️ Missing weather", f"{missing_weather:,}", delta=f"Completeness {completeness:.1f}%",
          delta_color="off")

st.write("")

# ──────────────────────────────────────────────────────────────────────────────
# Tabs
# ──────────────────────────────────────────────────────────────────────────────
tab_overview, tab_power, tab_weather, tab_pr, tab_compare, tab_quality, tab_reports = st.tabs([
    "📊 Overview", "⚡ Power", "🌦️ Weather", "📈 Performance Ratio",
    "🏭 Inverter Comparison", "🧪 Data Quality", "📋 Reports",
])

# Daily summary (shared)
daily = (
    ts.dropna(subset=["AC_POWER", "expected_power"])
    .groupby("date")
    .agg(actual=("AC_POWER", "sum"), expected=("expected_power", "sum"),
         irradiation=("IRRADIATION", "mean"), low=("low_count", "sum"))
    .reset_index()
)
daily["actual"] *= INTERVAL_H
daily["expected"] *= INTERVAL_H
daily["pr"] = np.where(daily["expected"] > 0, daily["actual"] / daily["expected"], np.nan)


# ── Overview ──────────────────────────────────────────────────────────────────
with tab_overview:
    c_left, c_right = st.columns([1, 2])

    with c_left:
        pr_val = 0 if np.isnan(overall_pr) else overall_pr * 100
        watch_hi = max(90, threshold * 100 + 5)
        gauge = go.Figure(go.Indicator(
            mode="gauge+number+delta",
            value=pr_val,
            number={"suffix": "%", "font": {"size": 44}},
            delta={"reference": threshold * 100, "suffix": " pts", "valueformat": ".1f"},
            title={"text": "Overall performance ratio", "font": {"size": 16}},
            gauge={
                "axis": {"range": [0, 120], "ticksuffix": "%"},
                "bar": {"color": COLORS["actual"], "thickness": 0.28},
                "steps": [
                    {"range": [0, threshold * 100], "color": "rgba(239,68,68,0.25)"},
                    {"range": [threshold * 100, watch_hi], "color": "rgba(249,115,22,0.22)"},
                    {"range": [watch_hi, 120], "color": "rgba(16,185,129,0.22)"},
                ],
                "threshold": {"line": {"color": COLORS["low"], "width": 4}, "value": threshold * 100},
            },
        ))
        style_fig(gauge, height=330, legend=False)
        gauge.update_layout(margin=dict(l=30, r=30, t=60, b=10))
        st.plotly_chart(gauge)

    with c_right:
        fig_daily = make_subplots(specs=[[{"secondary_y": True}]])
        fig_daily.add_bar(x=daily["date"], y=daily["expected"], name="Expected energy",
                          marker_color=COLORS["expected"], opacity=0.45)
        fig_daily.add_bar(x=daily["date"], y=daily["actual"], name="Actual energy",
                          marker_color=COLORS["actual"])
        fig_daily.add_scatter(x=daily["date"], y=daily["pr"], name="Daily PR", mode="lines+markers",
                              line=dict(color=COLORS["low"], width=2), secondary_y=True)
        fig_daily.add_hline(y=threshold, line_dash="dot", line_color=COLORS["low"], secondary_y=True)
        fig_daily.update_layout(barmode="overlay", title="Daily energy: actual vs expected")
        fig_daily.update_yaxes(title_text="Energy (kWh)", secondary_y=False)
        pr_top = max(1.1, float(np.nanmax(daily["pr"])) * 1.05) if daily["pr"].notna().any() else 1.1
        fig_daily.update_yaxes(title_text="Performance ratio", tickformat=".0%", secondary_y=True,
                               showgrid=False, range=[0, pr_top], dtick=0.2)
        style_fig(fig_daily, height=330)
        st.plotly_chart(fig_daily)

    # Automatic insights
    st.markdown("#### 🔍 Key findings")
    insights = []
    if energy_expected > 0:
        insights.append(
            f"Generated **{fmt(energy_actual)} kWh** against **{fmt(energy_expected)} kWh** expected "
            f"(**{energy_gap_pct:+.1f}%**)."
        )
    valid_days = daily.dropna(subset=["pr"])
    if len(valid_days) >= 2:
        worst = valid_days.loc[valid_days["pr"].idxmin()]
        best = valid_days.loc[valid_days["pr"].idxmax()]
        insights.append(
            f"Weakest day: **{worst['date']:%d %b %Y}** (PR {worst['pr']:.1%}); "
            f"strongest day: **{best['date']:%d %b %Y}** (PR {best['pr']:.1%})."
        )
        below_days = int((valid_days["pr"] < threshold).sum())
        insights.append(f"**{below_days}** of {len(valid_days)} days had a daily PR below {threshold:.0%}.")
    low_hours = data.loc[data["low"], "DATE_TIME"].dt.hour
    if not low_hours.empty:
        top_hour = int(low_hours.mode().iloc[0])
        share = (low_hours == top_hour).mean()
        insights.append(
            f"Low-output readings cluster around **{top_hour:02d}:00–{top_hour + 1:02d}:00** "
            f"({share:.0%} of flags). Recurring same-hour losses can point to shading or soiling — worth checking on site."
        )
    day_pts = ts[ts["daylight"]].dropna(subset=["AMBIENT_TEMPERATURE", "performance_ratio"])
    if len(day_pts) > 20:
        r = day_pts["AMBIENT_TEMPERATURE"].corr(day_pts["performance_ratio"])
        if pd.notna(r) and r < -0.3:
            insights.append(f"PR tends to fall as ambient temperature rises (r = {r:.2f}), consistent with thermal derating.")
        elif pd.notna(r):
            insights.append(f"No strong link between ambient temperature and PR (r = {r:.2f}).")
    if completeness < 95:
        insights.append(f"⚠️ Data completeness is only **{completeness:.1f}%** — some gaps may hide or inflate losses.")
    if not insights:
        insights.append("Not enough data in the selected range to generate findings.")
    for line in insights:
        st.markdown(f"- {line}")


# ── Power ────────────────────────────────────────────────────────────────────
with tab_power:
    st.markdown("#### ⚡ Actual vs expected power")
    st.markdown('<div class="section-note">Shaded area = shortfall. Red markers = low-output readings. '
                'Drag the slider below the chart to zoom.</div>', unsafe_allow_html=True)

    fig1 = go.Figure()
    fig1.add_scatter(x=ts["DATE_TIME"], y=ts["expected_power"], name="Expected power",
                     line=dict(color=COLORS["expected"], width=1.6, dash="dash"))
    fig1.add_scatter(x=ts["DATE_TIME"], y=ts["AC_POWER"], name="Actual AC power",
                     line=dict(color=COLORS["actual"], width=2),
                     fill="tonexty", fillcolor="rgba(239,68,68,0.12)")
    low_pts = ts[ts["low"]]
    fig1.add_scatter(x=low_pts["DATE_TIME"], y=low_pts["AC_POWER"], name="Low output", mode="markers",
                     marker=dict(color=COLORS["low"], size=7, symbol="x"))
    if HAS_DC:
        fig1.add_scatter(x=ts["DATE_TIME"], y=ts["DC_POWER"], name="DC power", visible="legendonly",
                         line=dict(color=COLORS["module_temp"], width=1))
    fig1.update_xaxes(rangeslider=dict(visible=True, thickness=0.06))
    fig1.update_yaxes(title_text="Power (kW)")
    style_fig(fig1, height=460)
    st.plotly_chart(fig1)

    c1, c2 = st.columns(2)
    with c1:
        hourly = ts.groupby("hour")[["AC_POWER", "expected_power"]].mean().reset_index()
        fig_h = go.Figure()
        fig_h.add_scatter(x=hourly["hour"], y=hourly["expected_power"], name="Expected",
                          line=dict(color=COLORS["expected"], dash="dash"))
        fig_h.add_scatter(x=hourly["hour"], y=hourly["AC_POWER"], name="Actual",
                          line=dict(color=COLORS["actual"], width=3), fill="tozeroy",
                          fillcolor="rgba(245,158,11,0.18)")
        fig_h.update_layout(title="Average daily profile (by hour)")
        fig_h.update_xaxes(title_text="Hour of day", dtick=2)
        fig_h.update_yaxes(title_text="Average power (kW)")
        style_fig(fig_h, height=360)
        st.plotly_chart(fig_h)

    with c2:
        sc = ts[ts["daylight"]].dropna(subset=["IRRADIATION", "AC_POWER"]).copy()
        sc["Status"] = np.where(sc["low"], "Low output", "Normal")
        fig_sc = px.scatter(
            sc, x="IRRADIATION", y="AC_POWER", color="Status",
            color_discrete_map={"Normal": COLORS["ok"], "Low output": COLORS["low"]},
            opacity=0.6, hover_data={"DATE_TIME": "|%d %b %H:%M", "performance_ratio": ":.2f"},
            title="AC power vs irradiation",
        )
        base = sc.sort_values("IRRADIATION")
        fig_sc.add_scatter(x=base["IRRADIATION"], y=base["expected_power"], mode="lines",
                           name="Expected baseline", line=dict(color=COLORS["expected"], width=2))
        fig_sc.update_traces(marker=dict(size=6), selector=dict(mode="markers"))
        fig_sc.update_xaxes(title_text="Irradiation")
        fig_sc.update_yaxes(title_text="AC power (kW)")
        style_fig(fig_sc, height=360, hover="closest")
        st.plotly_chart(fig_sc)


# ── Weather ──────────────────────────────────────────────────────────────────
with tab_weather:
    st.markdown("#### 🌦️ Weather conditions")
    fig_w = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08,
                          subplot_titles=("Solar irradiation", "Temperature"))
    fig_w.add_scatter(x=ts["DATE_TIME"], y=ts["IRRADIATION"], name="Irradiation",
                      line=dict(color=COLORS["irradiation"], width=1.6), fill="tozeroy",
                      fillcolor="rgba(251,191,36,0.25)", row=1, col=1)
    fig_w.add_scatter(x=ts["DATE_TIME"], y=ts["AMBIENT_TEMPERATURE"], name="Ambient temp",
                      line=dict(color=COLORS["temperature"], width=1.8), row=2, col=1)
    if HAS_MODULE_T:
        fig_w.add_scatter(x=ts["DATE_TIME"], y=ts["MODULE_TEMPERATURE"], name="Module temp",
                          line=dict(color=COLORS["module_temp"], width=1.4, dash="dot"), row=2, col=1)
    fig_w.update_yaxes(title_text="Irradiation", row=1, col=1)
    fig_w.update_yaxes(title_text="°C", row=2, col=1)
    style_fig(fig_w, height=520)
    st.plotly_chart(fig_w)

    c1, c2 = st.columns(2)
    with c1:
        tp = ts[ts["daylight"]].dropna(subset=["AMBIENT_TEMPERATURE", "performance_ratio"])
        fig_tp = px.scatter(
            tp, x="AMBIENT_TEMPERATURE", y="performance_ratio", color="IRRADIATION",
            color_continuous_scale="YlOrRd", opacity=0.75,
            title="Performance ratio vs ambient temperature",
            labels={"AMBIENT_TEMPERATURE": "Ambient temperature (°C)",
                    "performance_ratio": "Performance ratio", "IRRADIATION": "Irradiation"},
        )
        fig_tp.add_hline(y=threshold, line_dash="dash", line_color=COLORS["low"])
        fig_tp.update_yaxes(tickformat=".0%")
        style_fig(fig_tp, height=380, hover="closest")
        st.plotly_chart(fig_tp)

    with c2:
        wd = ts.groupby("date").agg(
            irr=("IRRADIATION", "mean"),
            tmax=("AMBIENT_TEMPERATURE", "max"),
            tmin=("AMBIENT_TEMPERATURE", "min"),
        ).reset_index()
        fig_wd = make_subplots(specs=[[{"secondary_y": True}]])
        fig_wd.add_bar(x=wd["date"], y=wd["irr"], name="Avg irradiation",
                       marker_color=COLORS["irradiation"], opacity=0.75)
        fig_wd.add_scatter(x=wd["date"], y=wd["tmax"], name="Max temp", mode="lines+markers",
                           line=dict(color=COLORS["temperature"]), secondary_y=True)
        fig_wd.add_scatter(x=wd["date"], y=wd["tmin"], name="Min temp", mode="lines+markers",
                           line=dict(color=COLORS["expected"], dash="dot"), secondary_y=True)
        fig_wd.update_layout(title="Daily weather summary")
        fig_wd.update_yaxes(title_text="Irradiation", secondary_y=False)
        fig_wd.update_yaxes(title_text="°C", secondary_y=True, showgrid=False)
        style_fig(fig_wd, height=380)
        st.plotly_chart(fig_wd)


# ── Performance ratio ────────────────────────────────────────────────────────
with tab_pr:
    st.markdown("#### 📈 Performance ratio (actual ÷ expected)")
    pr_ts = ts[ts["daylight"]]
    pr_line = ts["performance_ratio"].where(ts["daylight"])  # NaN at night -> line breaks
    fig4 = go.Figure()
    fig4.add_hrect(y0=0, y1=threshold, fillcolor="rgba(239,68,68,0.08)", line_width=0)
    fig4.add_scatter(x=ts["DATE_TIME"], y=pr_line, name="Performance ratio",
                     mode="lines", line=dict(color=COLORS["expected"], width=1.5), connectgaps=False)
    low_pr = pr_ts[pr_ts["low"]]
    fig4.add_scatter(x=low_pr["DATE_TIME"], y=low_pr["performance_ratio"], name="Below threshold",
                     mode="markers", marker=dict(color=COLORS["low"], size=6))
    fig4.add_hline(y=threshold, line_dash="dash", line_color=COLORS["low"],
                   annotation_text=f"{threshold:.0%} threshold", annotation_position="bottom left",
                   annotation_font_color=COLORS["low"])
    fig4.add_hline(y=1.0, line_dash="dot", line_color=COLORS["muted"])
    fig4.update_yaxes(tickformat=".0%", title_text="Performance ratio")
    fig4.update_xaxes(rangeslider=dict(visible=True, thickness=0.06))
    style_fig(fig4, height=420)
    st.plotly_chart(fig4)

    c1, c2 = st.columns([3, 2])
    with c1:
        heat = (
            pr_ts.pivot_table(index="hour", columns="date", values="performance_ratio", aggfunc="mean")
            .sort_index()
        )
        fig_hm = go.Figure(go.Heatmap(
            z=heat.values, x=[d.strftime("%d %b") for d in heat.columns], y=heat.index,
            colorscale=[[0, "#B91C1C"], [0.55, "#FBBF24"], [0.8, "#10B981"], [1, "#065F46"]],
            zmin=0.4, zmax=1.1, colorbar=dict(title="PR", tickformat=".0%"),
            hovertemplate="Date %{x}<br>Hour %{y}:00<br>PR %{z:.1%}<extra></extra>",
        ))
        fig_hm.update_layout(title="When does underperformance happen? (date × hour)")
        fig_hm.update_yaxes(title_text="Hour of day", dtick=2, autorange="reversed")
        style_fig(fig_hm, height=400, hover="closest", legend=False)
        st.plotly_chart(fig_hm)
        st.caption("Red cells that repeat at the same hour across days usually point to a site issue "
                   "(shading, soiling, clipping) rather than weather.")

    with c2:
        fig_hist = px.histogram(pr_ts.dropna(subset=["performance_ratio"]), x="performance_ratio",
                                nbins=40, title="PR distribution (daylight)",
                                color_discrete_sequence=[COLORS["expected"]])
        fig_hist.add_vline(x=threshold, line_dash="dash", line_color=COLORS["low"],
                           annotation_text=f"{threshold:.0%}")
        fig_hist.update_xaxes(tickformat=".0%", title_text="Performance ratio")
        fig_hist.update_yaxes(title_text="Readings")
        style_fig(fig_hist, height=400, hover="closest", legend=False)
        st.plotly_chart(fig_hist)


# ── Inverter comparison ──────────────────────────────────────────────────────
with tab_compare:
    st.markdown("#### 🏭 How do inverters compare?")
    st.markdown('<div class="section-note">Uses all inverters for the selected dates '
                '(ignores the inverter filter).</div>', unsafe_allow_html=True)

    vd = df_dates[df_dates["AC_POWER"].notna() & df_dates["expected_power"].notna()]
    inv = (
        df_dates.groupby("INVERTER")
        .agg(readings=("DATE_TIME", "size"), low=("low", "sum"), daylight=("daylight", "sum"),
             missing_power=("missing_power", "sum"), missing_weather=("missing_weather", "sum"))
        .join(vd.groupby("INVERTER").agg(actual=("AC_POWER", "sum"), expected=("expected_power", "sum")))
        .reset_index()
    )
    inv["actual"] = inv["actual"] * INTERVAL_H
    inv["expected"] = inv["expected"] * INTERVAL_H
    inv["pr"] = np.where(inv["expected"] > 0, inv["actual"] / inv["expected"], np.nan)
    inv["low_pct"] = np.where(inv["daylight"] > 0, inv["low"] / inv["daylight"], np.nan)
    inv["lost"] = (inv["expected"] - inv["actual"]).clip(lower=0)
    inv = inv.sort_values("pr")

    def pr_color(v):
        if pd.isna(v):
            return COLORS["muted"]
        if v < threshold:
            return COLORS["low"]
        if v < max(0.9, threshold):
            return COLORS["watch"]
        return COLORS["ok"]

    c1, c2 = st.columns(2)
    with c1:
        bar_colors = [pr_color(v) for v in inv["pr"]]
        line_widths = [3 if (single and name == view_label) else 0 for name in inv["INVERTER"]]
        fig_inv = go.Figure(go.Bar(
            x=inv["pr"], y=inv["INVERTER"], orientation="h",
            marker=dict(color=bar_colors, line=dict(color="#111827", width=line_widths)),
            text=[fmt(v * 100, 1, "%") for v in inv["pr"]], textposition="outside",
            hovertemplate="%{y}<br>PR %{x:.1%}<extra></extra>",
        ))
        fig_inv.add_vline(x=threshold, line_dash="dash", line_color=COLORS["low"])
        fig_inv.update_layout(title="Performance ratio by inverter (worst at top)")
        fig_inv.update_xaxes(tickformat=".0%", range=[0, max(1.1, (inv["pr"].max() or 1) * 1.1)])
        fig_inv.update_yaxes(autorange="reversed")
        style_fig(fig_inv, height=max(360, 28 * len(inv) + 80), hover="closest", legend=False)
        st.plotly_chart(fig_inv)

    with c2:
        fig_loss = px.bar(
            inv.sort_values("lost", ascending=False), x="INVERTER", y="lost",
            color="low_pct", color_continuous_scale=[[0, "#FCD34D"], [0.5, "#F97316"], [1, "#B91C1C"]],
            labels={"lost": "Energy shortfall (kWh)", "INVERTER": "", "low_pct": "Low-output share"},
            title="Energy shortfall by inverter",
        )
        fig_loss.update_coloraxes(colorbar_tickformat=".0%")
        style_fig(fig_loss, height=max(360, 28 * len(inv) + 80), hover="closest", legend=False)
        st.plotly_chart(fig_loss)

    dd = vd.assign(date=vd["DATE_TIME"].dt.date).groupby(["INVERTER", "date"])[
        ["AC_POWER", "expected_power"]].sum()
    dd["pr"] = np.where(dd["expected_power"] > 0, dd["AC_POWER"] / dd["expected_power"], np.nan)
    hm = dd["pr"].unstack("date")
    hm = hm.reindex([n for n in inv["INVERTER"] if n in hm.index])
    if not hm.empty:
        fig_ihm = go.Figure(go.Heatmap(
            z=hm.values, x=[d.strftime("%d %b") for d in hm.columns], y=hm.index,
            colorscale=[[0, "#B91C1C"], [0.55, "#FBBF24"], [0.8, "#10B981"], [1, "#065F46"]],
            zmin=0.4, zmax=1.1, colorbar=dict(title="PR", tickformat=".0%"),
            hovertemplate="%{y}<br>%{x}<br>Daily PR %{z:.1%}<extra></extra>",
        ))
        fig_ihm.update_layout(title="Daily performance ratio — inverter × day")
        style_fig(fig_ihm, height=max(320, 26 * len(hm) + 120), hover="closest", legend=False)
        st.plotly_chart(fig_ihm)

    st.dataframe(
        inv[["INVERTER", "pr", "actual", "expected", "lost", "low", "low_pct", "missing_power", "missing_weather"]],
        hide_index=True,
        column_config={
            "INVERTER": "Inverter",
            "pr": st.column_config.ProgressColumn("Performance ratio", format="percent", min_value=0, max_value=1.2),
            "actual": st.column_config.NumberColumn("Actual kWh", format="%.0f"),
            "expected": st.column_config.NumberColumn("Expected kWh", format="%.0f"),
            "lost": st.column_config.NumberColumn("Shortfall kWh", format="%.0f"),
            "low": st.column_config.NumberColumn("Low readings"),
            "low_pct": st.column_config.NumberColumn("Low share", format="percent"),
            "missing_power": st.column_config.NumberColumn("Missing power"),
            "missing_weather": st.column_config.NumberColumn("Missing weather"),
        },
    )


# ── Data quality ─────────────────────────────────────────────────────────────
with tab_quality:
    st.markdown("#### 🧪 Data quality")
    q1, q2, q3 = st.columns(3)
    q1.metric("Completeness", f"{completeness:.1f}%")
    q2.metric("Missing power readings", f"{missing_power:,}")
    q3.metric("Missing weather readings", f"{missing_weather:,}")

    c1, c2 = st.columns([3, 2])
    with c1:
        dq = (
            data.assign(date=data["DATE_TIME"].dt.date)
            .groupby("date")[["missing_power", "missing_weather"]].sum()
            .reset_index()
            .melt(id_vars="date", var_name="Type", value_name="Readings")
        )
        dq["Type"] = dq["Type"].map({"missing_power": "Missing power", "missing_weather": "Missing weather"})
        fig_dq = px.bar(dq, x="date", y="Readings", color="Type", barmode="stack",
                        color_discrete_map={"Missing power": COLORS["low"], "Missing weather": COLORS["expected"]},
                        title="Missing readings per day")
        style_fig(fig_dq, height=360)
        st.plotly_chart(fig_dq)

    with c2:
        donut = pd.DataFrame({
            "Status": ["Complete", "Missing power only", "Missing weather only", "Missing both"],
            "Readings": [
                int((~data["missing_power"] & ~data["missing_weather"]).sum()),
                int((data["missing_power"] & ~data["missing_weather"]).sum()),
                int((~data["missing_power"] & data["missing_weather"]).sum()),
                int((data["missing_power"] & data["missing_weather"]).sum()),
            ],
        })
        fig_dn = px.pie(donut, names="Status", values="Readings", hole=0.6, title="Reading completeness",
                        color="Status",
                        color_discrete_map={"Complete": COLORS["ok"], "Missing power only": COLORS["low"],
                                            "Missing weather only": COLORS["expected"],
                                            "Missing both": COLORS["muted"]})
        fig_dn.update_traces(textinfo="percent", sort=False)
        style_fig(fig_dn, height=360, hover="closest")
        st.plotly_chart(fig_dn)

    st.info("Readings with missing data are kept in the dataset but excluded from energy and "
            "performance-ratio calculations, so long gaps can make totals look lower than reality.")


# ── Reports ──────────────────────────────────────────────────────────────────
with tab_reports:
    st.markdown("#### 📋 Low-output events")
    st.markdown('<div class="section-note">Consecutive low-output readings are grouped into events, '
                'so one long problem shows up as one row.</div>', unsafe_allow_html=True)

    def find_events(d: pd.DataFrame) -> pd.DataFrame:
        rows = []
        max_gap = pd.Timedelta(hours=INTERVAL_H * 1.5)
        for name, grp in d[d["low"]].sort_values("DATE_TIME").groupby("INVERTER"):
            event_id = (grp["DATE_TIME"].diff() > max_gap).cumsum()
            for _, e in grp.groupby(event_id):
                lost = (e["expected_power"] - e["AC_POWER"]).clip(lower=0).sum() * INTERVAL_H
                rows.append({
                    "Inverter": name,
                    "Start": e["DATE_TIME"].min(),
                    "End": e["DATE_TIME"].max(),
                    "Duration (h)": len(e) * INTERVAL_H,
                    "Readings": len(e),
                    "Energy lost (kWh)": lost,
                    "Min PR": e["performance_ratio"].min(),
                    "Avg irradiation": e["IRRADIATION"].mean(),
                })
        out = pd.DataFrame(rows)
        return out.sort_values("Energy lost (kWh)", ascending=False) if not out.empty else out

    events = find_events(data)
    low_data = data[data["low"]].copy()

    if events.empty:
        st.success("✅ No low-output readings found for this selection.")
    else:
        e1, e2, e3 = st.columns(3)
        e1.metric("Events", f"{len(events):,}")
        e2.metric("Longest event", f"{events['Duration (h)'].max():.2f} h")
        e3.metric("Energy lost in events", f"{events['Energy lost (kWh)'].sum():,.0f} kWh")

        st.dataframe(
            events, hide_index=True,
            column_config={
                "Start": st.column_config.DatetimeColumn(format="DD MMM YYYY, HH:mm"),
                "End": st.column_config.DatetimeColumn(format="DD MMM YYYY, HH:mm"),
                "Duration (h)": st.column_config.NumberColumn(format="%.2f"),
                "Energy lost (kWh)": st.column_config.NumberColumn(format="%.1f"),
                "Min PR": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1),
                "Avg irradiation": st.column_config.NumberColumn(format="%.3f"),
            },
        )

        st.markdown("#### ⚠️ Low-output readings (detail)")
        report_columns = ["INVERTER", "DATE_TIME", "AC_POWER", "expected_power",
                          "IRRADIATION", "AMBIENT_TEMPERATURE", "performance_ratio"]
        st.dataframe(
            low_data[report_columns], hide_index=True,
            column_config={
                "INVERTER": "Inverter",
                "DATE_TIME": st.column_config.DatetimeColumn("Date & time", format="DD MMM YYYY, HH:mm"),
                "AC_POWER": st.column_config.NumberColumn("AC power (kW)", format="%.1f"),
                "expected_power": st.column_config.NumberColumn("Expected (kW)", format="%.1f"),
                "IRRADIATION": st.column_config.NumberColumn("Irradiation", format="%.3f"),
                "AMBIENT_TEMPERATURE": st.column_config.NumberColumn("Ambient °C", format="%.1f"),
                "performance_ratio": st.column_config.ProgressColumn(
                    "Performance ratio", format="percent", min_value=0, max_value=1),
            },
        )

    st.markdown("#### 📥 Downloads")
    d1, d2, d3 = st.columns(3)
    d1.download_button(
        "📥 Underperformance report", data=low_data.drop(columns=["daylight", "low"]).to_csv(index=False),
        file_name="solar_underperformance_report.csv", mime="text/csv",
        disabled=low_data.empty, width="stretch",
    )
    d2.download_button(
        "📥 Event summary", data=events.to_csv(index=False) if not events.empty else "",
        file_name="solar_low_output_events.csv", mime="text/csv",
        disabled=events.empty, width="stretch",
    )
    d3.download_button(
        "📥 Complete data", data=data.drop(columns=["daylight", "low"]).to_csv(index=False),
        file_name="solar_complete_data.csv", mime="text/csv", width="stretch",
    )

    with st.expander("📋 View all records for this selection"):
        st.dataframe(data.drop(columns=["daylight", "low"]), hide_index=True)


# ──────────────────────────────────────────────────────────────────────────────
# Methodology & footer
# ──────────────────────────────────────────────────────────────────────────────
st.divider()
with st.expander("ℹ️ Methodology and assumptions"):
    st.markdown(
        f"""
- **Expected power** comes from a historical irradiation-based baseline built in the data pipeline.
- **Performance ratio (PR)** = actual AC power ÷ expected power. Overall and daily PR are
  *energy-weighted* (total actual ÷ total expected), so bright hours count more than dawn and dusk.
- **Low-output reading:** {"the `underperforming` flag stored in the database (80% rule)"
  if use_stored_flags else f"a daylight reading with PR below **{threshold:.0%}**"}.
- **Daylight** = expected power above 2% of its typical peak; night-time readings are left out of PR charts.
- **Energy (kWh)** is estimated as power × reading interval (≈{INTERVAL_H * 60:.0f} min), assuming AC_POWER is in kW.
- **Whole-plant view** sums power across inverters and averages weather readings at each timestamp.
- **Events** group consecutive low-output readings for the same inverter.
        """
    )

st.info(
    "Low-output periods are identified using a historical irradiation-based baseline and a "
    f"{threshold:.0%} threshold. These flags do not establish the cause of underperformance."
)

st.caption("Solar Plant Underperformance Investigation | Google Colab + Neon PostgreSQL + Streamlit")
