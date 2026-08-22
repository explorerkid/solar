from datetime import date, datetime, timedelta
import pandas as pd
import plotly.express as px
from plotly.subplots import make_subplots
import plotly.graph_objects as go
import requests
import streamlit as st

import config

# --- Page Configuration ---
st.set_page_config(
    page_title="Vsole Telemetry Console",
    page_icon="☀️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- Enterprise SaaS CSS ---
st.markdown("""
<style>
    /* Clean Base Theme */
    .stApp {
        background-color: #0e1117;
        color: #c9d1d9;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    }
    
    .block-container {
        padding-top: 2rem;
        padding-bottom: 2rem;
    }

    /* Flat, Professional KPI Cards */
    .kpi-wrapper {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 4px;
        padding: 16px 20px;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        height: 100%;
        box-shadow: none;
    }
    .kpi-title {
        color: #8b949e;
        font-size: 0.8rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.5px;
        margin-bottom: 8px;
    }
    .kpi-value {
        color: #c9d1d9;
        font-size: 1.8rem;
        font-weight: 500;
        line-height: 1.1;
    }
    .kpi-unit {
        color: #8b949e;
        font-size: 0.9rem;
        font-weight: 400;
        margin-left: 4px;
    }
    .kpi-footer {
        color: #58a6ff;
        font-size: 0.75rem;
        margin-top: 10px;
        font-weight: 400;
    }
    .kpi-footer-muted {
        color: #8b949e;
        font-size: 0.75rem;
        margin-top: 10px;
        font-weight: 400;
    }

    /* Hide Streamlit Clutter */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
</style>
""", unsafe_allow_html=True)


def render_kpi(title, value, unit, footer, is_active=False):
    footer_class = "kpi-footer" if is_active else "kpi-footer-muted"
    html = f"""
    <div class="kpi-wrapper">
        <div class="kpi-title">{title}</div>
        <div class="kpi-value">{value}<span class="kpi-unit">{unit}</span></div>
        <div class="{footer_class}">{footer}</div>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)


# --- Sidebar Navigation & Config ---
st.sidebar.title("System Operations")
st.sidebar.markdown("---")
page = st.sidebar.radio("Console Modules", ["Live Telemetry", "Forecast Models"])

st.sidebar.markdown("---")
enable_auto_refresh = st.sidebar.checkbox("Enable Kiosk Mode (60s Refresh)", value=False)
if enable_auto_refresh:
    st.sidebar.caption("Sync: Active")
    st.markdown("<meta http-equiv='refresh' content='60'>", unsafe_allow_html=True)


# --- API Engine ---
@st.cache_data(ttl=60 if enable_auto_refresh else 300)
def fetch_telemetry(api_type, date_str):
    session = requests.Session()
    headers = {
        "Origin": "https://vsolepulse.com",
        "Referer": "https://vsolepulse.com/",
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json",
    }
    
    login = session.post(
        "https://api.vsolepulse.com/v1/auth/login",
        json={"username_or_email": config.USERNAME, "password": config.PASSWORD},
        headers=headers,
    )
    
    if login.status_code != 200:
        return None, None, f"Authentication Failed (HTTP {login.status_code})"
    
    res_data = login.json()
    token = res_data.get("token") or res_data.get("data", {}).get("token") or res_data.get("access_token")
    
    if not token: 
        return None, None, f"Token generation failure. Server payload: {res_data}"
    
    headers["Authorization"] = f"Bearer {token}"
    stats_res = session.get("https://api.vsolepulse.com/v1/dashboard/stats", headers=headers)
    chart_res = session.get(
        "https://api.vsolepulse.com/v1/dashboard/plants/chart",
        headers=headers, params={"type": api_type, "date": date_str}
    )
    return stats_res.json().get("data", {}), chart_res.json().get("data", {}), None

@st.cache_data(ttl=3600)
def fetch_weather():
    url = f"https://api.open-meteo.com/v1/forecast?latitude={config.LAT}&longitude={config.LON}&hourly=cloudcover,shortwave_radiation&daily=shortwave_radiation_sum,precipitation_sum&timezone=Asia%2FKolkata"
    res = requests.get(url)
    return res.json() if res.status_code == 200 else {}

def send_alert(message):
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID: return False
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
    requests.post(url, json={"chat_id": config.TELEGRAM_CHAT_ID, "text": message})
    return True


# ==============================================================================
# PAGE 1: LIVE DASHBOARD
# ==============================================================================
if page == "Live Telemetry":
    st.subheader("Live Inverter Telemetry")

    col_v1, col_v2 = st.columns([1, 1])
    with col_v1: view_mode = st.selectbox("Aggregation Interval", ["Day", "Month", "Year"], label_visibility="collapsed")
    with col_v2: selected_date = st.date_input("Query Date", date.today(), label_visibility="collapsed")

    api_type = "day" if view_mode == "Day" else ("month" if view_mode == "Month" else "year")
    date_param = selected_date.isoformat() if view_mode == "Day" else (selected_date.strftime("%Y-%m") if view_mode == "Month" else selected_date.strftime("%Y"))

    with st.spinner("Establishing secure connection to Vsole API..."):
        stats, chart, error = fetch_telemetry(api_type, date_param)

    if error:
        st.error(error) 
    else:
        x_axis = chart.get("xAxisData", [])
        power_data = chart.get("powerData", [])
        energy_data = chart.get("energyData", [])

        current_power = power_data[-1] if power_data else 0.0
        total_energy = sum(energy_data) if energy_data else 0.0

        if view_mode == "Day":
            peak_val = max(power_data) if power_data else 0.0
            peak_idx = power_data.index(peak_val) if power_data and peak_val in power_data else 0
            peak_title, peak_unit = "Peak Output (Power)", "kW"
            peak_timing = f"Recorded at {x_axis[peak_idx].split('T')[1][:5]}" if x_axis else "Today"
        elif view_mode == "Month":
            peak_val = max(energy_data) if energy_data else 0.0
            peak_idx = energy_data.index(peak_val) if energy_data and peak_val in energy_data else 0
            peak_title, peak_unit = "Peak Output (Yield)", "kWh"
            peak_timing = f"Recorded on {pd.to_datetime(x_axis[peak_idx]).strftime('%Y-%m-%d')}" if x_axis else "This month"
        else:
            peak_val = max(energy_data) if energy_data else 0.0
            peak_idx = energy_data.index(peak_val) if energy_data and peak_val in energy_data else 0
            peak_title, peak_unit = "Peak Output (Yield)", "kWh"
            peak_timing = f"Recorded in {pd.to_datetime(x_axis[peak_idx]).strftime('%Y-%m')}" if x_axis else "This year"

        raw_status = stats.get("status") or stats.get("deviceStatus") or stats.get("state") or "Offline"
        
        def find_stat(stats_dict, keys):
            for k, v in stats_dict.items():
                if any(kw in k.lower() for kw in keys) and isinstance(v, (int, float, str)): return v
            return "N/A"
        lifetime_gen = stats.get("totalEnergy") or stats.get("totalYield") or find_stat(stats, ["total", "cumulative", "lifetime"])

        # --- Top KPI Row ---
        c1, c2, c3, c4 = st.columns(4)
        with c1: render_kpi("Current Load", current_power, "kW", f"Status: {raw_status}", is_active=(current_power>0))
        with c2: render_kpi(f"Yield ({view_mode})", round(total_energy, 2), "kWh", "Aggregated Production", is_active=True)
        with c3: render_kpi(peak_title, peak_val, peak_unit, peak_timing)
        with c4: render_kpi("Lifetime Yield", lifetime_gen, "kWh", "Total System Production")
        
        st.markdown("<br>", unsafe_allow_html=True)

        # --- Main Chart ---
        if x_axis:
            df = pd.DataFrame({
                "Time": pd.to_datetime(x_axis),
                "Power (kW)": power_data if power_data else [0]*len(x_axis),
                "Energy (kWh)": energy_data if energy_data else [0]*len(x_axis),
            })
            df.set_index("Time", inplace=True)

            if view_mode == "Day":
                df = df.between_time("06:00", "19:00") 

            fig = make_subplots(specs=[[{"secondary_y": True}]])

            if view_mode == "Day":
                # Clean, professional line chart (No neon fills, professional corporate blue)
                fig.add_trace(go.Scatter(
                    x=df.index, y=df["Power (kW)"], name="Power (kW)", mode="lines",
                    line_shape="spline", line=dict(color="#2980b9", width=2.5),
                    fill=None 
                ), secondary_y=False)
                # Subtle slate gray bars for energy
                fig.add_trace(go.Bar(
                    x=df.index, y=df["Energy (kWh)"], name="Energy (kWh)",
                    marker_color="#34495e", opacity=0.4
                ), secondary_y=True)
            else:
                fig.add_trace(go.Bar(
                    x=df.index, y=df["Energy (kWh)"], name=f"Energy Yield",
                    marker_color="#2980b9", opacity=0.8
                ), secondary_y=False)

            fig.update_layout(
                template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                hovermode="x unified", title=f"Generation Profile ({view_mode})",
                margin=dict(l=10, r=10, t=40, b=10),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
            )
            fig.update_xaxes(showgrid=True, gridcolor="#21262d", tickfont=dict(color="#8b949e"))
            fig.update_yaxes(title_text="Power (kW)" if view_mode == "Day" else "Energy (kWh)", rangemode="tozero", gridcolor="#21262d", tickfont=dict(color="#8b949e"), secondary_y=False)
            if view_mode == "Day": fig.update_yaxes(title_text="Energy (kWh)", rangemode="tozero", showgrid=False, tickfont=dict(color="#8b949e"), secondary_y=True)

            st.plotly_chart(fig, use_container_width=True)

        # --- Control Panel ---
        col_gauge, col_alert = st.columns([1.5, 2.5])
        with col_gauge:
            # Sleek, thin-line telemetry gauge
            fig_gauge = go.Figure(go.Indicator(
                mode="gauge+number", value=float(current_power),
                number={"suffix": " kW", "font": {"size": 22, "color": "#c9d1d9"}},
                title={"text": "Instantaneous Load", "font": {"size": 12, "color": "#8b949e"}},
                gauge={
                    "axis": {"range": [0, config.SYSTEM_CAPACITY_KW], "tickwidth": 1, "tickcolor": "#30363d"},
                    "bar": {"color": "#2980b9", "thickness": 0.15},
                    "bgcolor": "rgba(255,255,255,0.02)",
                    "steps": [
                        {"range": [0, config.SYSTEM_CAPACITY_KW], "color": "#161b22"}
                    ],
                }
            ))
            fig_gauge.update_layout(height=200, margin=dict(l=20, r=20, t=30, b=10), paper_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig_gauge, use_container_width=True)

        with col_alert:
            st.markdown("<br><br>", unsafe_allow_html=True)
            if st.button("Dispatch Status Report via API", use_container_width=True):
                msg = f"System Report ({view_mode})\nPower: {current_power} kW\nYield: {round(total_energy, 2)} kWh\n{peak_title}: {peak_val} {peak_unit}\nStatus: {raw_status}"
                if send_alert(msg): st.toast("Report dispatched successfully.")
                else: st.error("Failed to dispatch alert.")


# ==============================================================================
# PAGE 2: FORECASTING & MODELS
# ==============================================================================
elif page == "Forecast Models":
    st.subheader("Atmospheric Generation Models")
    st.caption(f"Coordinate Mapping: **{config.LAT}°N, {config.LON}°E**")

    with st.spinner("Processing irradiance models..."):
        weather = fetch_weather()
        _, today_chart, _ = fetch_telemetry("day", date.today().isoformat())

    if not weather:
        st.error("Meteorological API connection timeout.")
    else:
        hourly = weather.get("hourly", {})
        daily = weather.get("daily", {})

        actual_power = today_chart.get("powerData", []) if today_chart else []
        actual_kwh = sum(today_chart.get("energyData", [])) if today_chart else 0.0

        all_hours = pd.to_datetime(hourly.get("time", []))
        today_irr = hourly.get("shortwave_radiation", [])[:24]
        today_clouds = hourly.get("cloudcover", [])[:24]
        
        today_modelled_kw = [round((irr / 1000.0) * config.SYSTEM_CAPACITY_KW * 0.75, 2) for irr in today_irr]
        modelled_kwh = round(sum(today_modelled_kw), 2)
        variance = round(actual_kwh - modelled_kwh, 2)
        ratio = round((actual_kwh / modelled_kwh * 100), 1) if modelled_kwh > 0 else 0.0

        b1, b2, b3, b4 = st.columns(4)
        with b1: render_kpi("Actual Yield", round(actual_kwh, 2), "kWh", "Inverter Telemetry")
        with b2: render_kpi("Modelled Target", modelled_kwh, "kWh", "Irradiance Calculation")
        with b3: render_kpi("Variance", f"{variance:+}", "kWh", f"Ratio: {ratio}%")
        with b4:
            health = "Optimal" if ratio >= 90 else ("Attenuated" if ratio >= 70 else "Severe Loss")
            render_kpi("System Health", health, "", "Performance Index")
            
        st.markdown("<br>", unsafe_allow_html=True)

        if actual_power and len(today_modelled_kw) == 24:
            df_cmp = pd.DataFrame({
                "Time": all_hours[:24],
                "Actual (kW)": actual_power[:24],
                "Potential (kW)": today_modelled_kw,
                "Clouds (%)": today_clouds,
            }).set_index("Time").between_time("06:00", "19:00") 

            fig_cmp = make_subplots(specs=[[{"secondary_y": True}]])
            
            fig_cmp.add_trace(go.Scatter(
                x=df_cmp.index, y=df_cmp["Actual (kW)"], name="Actual Output",
                mode="lines", line_shape="spline", line=dict(color="#2980b9", width=2.5)
            ), secondary_y=False)
            
            fig_cmp.add_trace(go.Scatter(
                x=df_cmp.index, y=df_cmp["Potential (kW)"], name="Theoretical Limit",
                mode="lines", line_shape="spline", line=dict(color="#7f8c8d", width=1.5, dash="dash")
            ), secondary_y=False)
            
            fig_cmp.add_trace(go.Scatter(
                x=df_cmp.index, y=df_cmp["Clouds (%)"], name="Cloud Cover",
                mode="lines", line_shape="spline", line=dict(color="#34495e", width=1.5, dash="dot"), opacity=0.5
            ), secondary_y=True)

            fig_cmp.update_layout(
                template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                hovermode="x unified", title="Actual vs Theoretical Curve (06:00 - 19:00)",
                margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
            )
            fig_cmp.update_xaxes(showgrid=True, gridcolor="#21262d", tickfont=dict(color="#8b949e"))
            fig_cmp.update_yaxes(title_text="Power (kW)", rangemode="tozero", gridcolor="#21262d", tickfont=dict(color="#8b949e"), secondary_y=False)
            fig_cmp.update_yaxes(title_text="Cloud Cover (%)", range=[0, 100], showgrid=False, tickfont=dict(color="#8b949e"), secondary_y=True)
            st.plotly_chart(fig_cmp, use_container_width=True)

        rad_sums = daily.get("shortwave_radiation_sum", [])
        pred_yields = [round((rad / 3.6) * config.SYSTEM_CAPACITY_KW * 0.75, 2) for rad in rad_sums]

        df_daily = pd.DataFrame({
            "Date": [datetime.strptime(d, "%Y-%m-%d").strftime("%Y-%m-%d") for d in daily.get("time", [])],
            "Predicted Energy (kWh)": pred_yields
        })

        fig_7day = px.bar(
            df_daily, x="Date", y="Predicted Energy (kWh)", text="Predicted Energy (kWh)",
            title="7-Day Generation Forecast"
        )
        fig_7day.update_traces(textposition="outside", marker_color="#2980b9")
        fig_7day.update_layout(
            template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", 
            margin=dict(l=10, r=10, t=40, b=10)
        )
        fig_7day.update_xaxes(showgrid=False, gridcolor="#21262d", tickfont=dict(color="#8b949e"))
        fig_7day.update_yaxes(showgrid=True, gridcolor="#21262d", tickfont=dict(color="#8b949e"))
        st.plotly_chart(fig_7day, use_container_width=True)