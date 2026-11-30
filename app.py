import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from sqlalchemy import create_engine, text

st.set_page_config(page_title="Solar Plant Analytics", page_icon="☀️", layout="wide")

# Simple card styling for the metrics
st.markdown("""
<style>
[data-testid="stMetric"] {
    background: rgba(148,163,184,0.08);
    border: 1px solid rgba(148,163,184,0.25);
    border-radius: 12px; padding: 12px 16px;
}
</style>
""", unsafe_allow_html=True)


# ---------- Load data ----------
@st.cache_data(ttl=300)
def load_data():
    url = st.secrets["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://", 1)
    engine = create_engine(url, pool_pre_ping=True)
    with engine.connect() as conn:
        df = pd.read_sql(text("SELECT * FROM solar_readings"), conn)

    df["DATE_TIME"] = pd.to_datetime(df["DATE_TIME"])
    for col in ["underperforming", "missing_power", "missing_weather"]:
        df[col] = df[col].astype(str).str.lower().isin(["true", "t", "1"])
    return df


try:
    df = load_data()
except Exception:
    st.error("Database connection failed. Check Neon credentials.")
    st.stop()


# ---------- Sidebar ----------
st.sidebar.header("☀️ Filters")

inverter_ids = sorted(df["SOURCE_KEY"].dropna().unique())
names = {inv: f"Inverter {i + 1}" for i, inv in enumerate(inverter_ids)}
inverter = st.sidebar.selectbox("Inverter", inverter_ids, format_func=lambda x: names[x])

data = df[df["SOURCE_KEY"] == inverter].sort_values("DATE_TIME")

min_d, max_d = data["DATE_TIME"].min().date(), data["DATE_TIME"].max().date()
dates = st.sidebar.date_input("Date range", (min_d, max_d), min_value=min_d, max_value=max_d)
if len(dates) == 2:
    data = data[data["DATE_TIME"].dt.date.between(dates[0], dates[1])]

if data.empty:
    st.warning("No data available for selected dates.")
    st.stop()


# ---------- Header & KPIs ----------
st.title("☀️ Solar Plant Underperformance Investigation")
st.caption(f"{names[inverter]} · {data['DATE_TIME'].min():%d %b %Y} → {data['DATE_TIME'].max():%d %b %Y}")

low = data[data["underperforming"]]
avg_pr = data["AC_POWER"].sum() / data["expected_power"].sum()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Total Readings", f"{len(data):,}")
c2.metric("Avg Performance Ratio", f"{avg_pr:.1%}")
c3.metric("Low Output Periods", len(low))
c4.metric("Missing Data", int(data["missing_power"].sum() + data["missing_weather"].sum()))


# ---------- Charts ----------
GREEN, RED, BLUE, AMBER, GOLD, PINK = "#10B981", "#EF4444", "#93C5FD", "#F59E0B", "#FBBF24", "#EC4899"
step_h = data["DATE_TIME"].diff().median().total_seconds() / 3600  # reading interval in hours

# One row per day: much easier to read than thousands of 15-min points
data["date"] = data["DATE_TIME"].dt.date
daily = data.groupby("date").agg(actual=("AC_POWER", "sum"), expected=("expected_power", "sum"),
                                 irradiation=("IRRADIATION", "mean"), temp=("AMBIENT_TEMPERATURE", "max"),
                                 low=("underperforming", "sum")).reset_index()
daily["actual"] *= step_h
daily["expected"] *= step_h
daily["pr"] = daily["actual"] / daily["expected"]


def tidy(fig, height=420, xfmt="%d %b"):
    fig.update_layout(height=height, margin=dict(t=30, b=10, l=10, r=10), font=dict(size=14),
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)", bargap=0.25,
                      legend=dict(orientation="h", y=1.1, x=1, xanchor="right", title=None))
    fig.update_xaxes(showgrid=False, tickformat=xfmt)
    fig.update_yaxes(gridcolor="rgba(148,163,184,0.2)")
    return fig


tab1, tab2, tab3, tab4 = st.tabs(["⚡ Power", "🌦️ Weather", "📈 Performance Ratio", "📋 Report"])

with tab1:
    st.subheader("Daily energy: actual vs expected")
    fig = go.Figure()
    fig.add_bar(x=daily["date"], y=daily["expected"], name="Expected", marker_color=BLUE)
    fig.add_bar(x=daily["date"], y=daily["actual"], name="Actual", marker_color=AMBER)
    fig.update_layout(barmode="group", hovermode="x unified")
    fig.update_yaxes(title="Energy (kWh)")
    st.plotly_chart(tidy(fig))

    st.subheader("Zoom into one day")
    day = st.selectbox("Pick a day", daily["date"][::-1], format_func=lambda d: d.strftime("%d %b %Y"))
    one = data[data["date"] == day]
    one_low = one[one["underperforming"]]
    fig = go.Figure()
    fig.add_scatter(x=one["DATE_TIME"], y=one["expected_power"], name="Expected",
                    line=dict(color="#3B82F6", dash="dash", width=2))
    fig.add_scatter(x=one["DATE_TIME"], y=one["AC_POWER"], name="Actual", fill="tozeroy",
                    line=dict(color=AMBER, width=3), fillcolor="rgba(245,158,11,0.2)")
    fig.add_scatter(x=one_low["DATE_TIME"], y=one_low["AC_POWER"], name="Low output",
                    mode="markers", marker=dict(color=RED, size=10))
    fig.update_layout(hovermode="x unified")
    fig.update_yaxes(title="AC Power")
    st.plotly_chart(tidy(fig, 380, xfmt="%H:%M"))

with tab2:
    st.subheader("Daily weather")
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_bar(x=daily["date"], y=daily["irradiation"], name="Avg irradiation", marker_color=GOLD)
    fig.add_scatter(x=daily["date"], y=daily["temp"], name="Max temperature (°C)", mode="lines+markers",
                    line=dict(color=PINK, width=3), marker=dict(size=7), secondary_y=True)
    fig.update_layout(hovermode="x unified")
    fig.update_yaxes(title="Irradiation", secondary_y=False)
    fig.update_yaxes(title="°C", secondary_y=True, showgrid=False, tickformat=".0f")
    st.plotly_chart(tidy(fig))

with tab3:
    st.subheader("Daily performance ratio")
    fig = go.Figure(go.Bar(
        x=daily["date"], y=daily["pr"],
        marker_color=[GREEN if v >= 0.8 else RED for v in daily["pr"]],
        text=[f"{v:.0%}" for v in daily["pr"]] if len(daily) <= 14 else None,  # labels only when readable
        textposition="outside",
        customdata=daily["low"],
        hovertemplate="%{x|%d %b}<br>PR %{y:.1%}<br>%{customdata} low readings<extra></extra>",
    ))
    fig.add_hline(y=0.8, line_dash="dash", line_color=RED)
    fig.update_yaxes(tickformat=".0%", range=[0, 1.15])
    st.plotly_chart(tidy(fig))
    st.caption("🟢 at or above 80% · 🔴 below 80% of expected · dashed line = 80% threshold · hover a bar for details")

with tab4:
    if low.empty:
        st.success("No low-output readings found.")
    else:
        st.warning(f"{len(low)} low-output readings detected.")
        cols = ["DATE_TIME", "AC_POWER", "expected_power", "IRRADIATION", "performance_ratio"]
        st.dataframe(low[cols], hide_index=True)
        st.download_button("📥 Download Report", low[cols].to_csv(index=False),
                           "solar_underperformance_report.csv", "text/csv")


st.info("Low-output periods use a historical irradiation-based baseline and an 80% threshold. "
        "These flags do not establish the cause of underperformance.")
