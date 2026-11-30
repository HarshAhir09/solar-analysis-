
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
def tidy(fig, height=400):
    fig.update_layout(height=height, margin=dict(t=40, b=10), hovermode="x unified",
                      legend=dict(orientation="h", y=1.08, x=1, xanchor="right"))
    return fig


tab1, tab2, tab3, tab4 = st.tabs(["⚡ Power", "🌦️ Weather", "📈 Performance Ratio", "📋 Report"])

with tab1:
    fig = go.Figure()
    fig.add_scatter(x=data["DATE_TIME"], y=data["expected_power"], name="Expected",
                    line=dict(color="#3B82F6", dash="dash"))
    fig.add_scatter(x=data["DATE_TIME"], y=data["AC_POWER"], name="Actual",
                    line=dict(color="#F59E0B"))
    fig.add_scatter(x=low["DATE_TIME"], y=low["AC_POWER"], name="Low output", mode="markers",
                    marker=dict(color="#EF4444", size=7, symbol="x"))
    fig.update_yaxes(title="AC Power")
    st.plotly_chart(tidy(fig))

with tab2:
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True,
                        subplot_titles=("Solar Irradiation", "Ambient Temperature (°C)"))
    fig.add_scatter(x=data["DATE_TIME"], y=data["IRRADIATION"], name="Irradiation",
                    fill="tozeroy", line=dict(color="#FBBF24"), row=1, col=1)
    fig.add_scatter(x=data["DATE_TIME"], y=data["AMBIENT_TEMPERATURE"], name="Temperature",
                    line=dict(color="#EC4899"), row=2, col=1)
    st.plotly_chart(tidy(fig, 500))

with tab3:
    fig = go.Figure()
    fig.add_scatter(x=data["DATE_TIME"], y=data["performance_ratio"], name="Performance ratio",
                    line=dict(color="#3B82F6"))
    fig.add_hline(y=0.8, line_dash="dash", line_color="red", annotation_text="80% Threshold")
    fig.update_yaxes(tickformat=".0%")
    st.plotly_chart(tidy(fig))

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
