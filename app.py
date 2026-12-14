import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import folium
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from streamlit_folium import st_folium
from dotenv import load_dotenv

load_dotenv()

st.set_page_config(
    page_title="Western Cape Kayak Marine Forecast",
    page_icon="🛶",
    layout="wide",
    initial_sidebar_state="collapsed",
)

SAST = ZoneInfo("Africa/Johannesburg")
DATA_DIR = Path(__file__).resolve().parent / "data"
HOST = "dbc-4cb9959c-3d04.cloud.databricks.com"
HTTP_PATH = "/sql/1.0/warehouses/7addac8f74eaa5c8"

STATUS_STYLES = {
    "GO - Ideal": {
        "bg": "#15803d",
        "border": "#22c55e",
        "badge_bg": "rgba(21, 128, 61, 0.16)",
        "text": "#4ade80",
        "short": "GO",
        "dot": "🟢",
    },
    "CAUTION - Marginal": {
        "bg": "#b45309",
        "border": "#f59e0b",
        "badge_bg": "rgba(180, 83, 9, 0.18)",
        "text": "#fbbf24",
        "short": "CAUTION",
        "dot": "🟡",
    },
    "NO-GO - Unsafe": {
        "bg": "#b91c1c",
        "border": "#ef4444",
        "badge_bg": "rgba(185, 28, 28, 0.18)",
        "text": "#f87171",
        "short": "NO-GO",
        "dot": "🔴",
    },
}

st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2rem;
        max-width: 1380px;
    }
    .hero-header {
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
        border: 1px solid #334155;
        border-radius: 14px;
        padding: 1.25rem 1.5rem;
        margin-bottom: 1rem;
    }
    .hero-title {
        font-size: 1.65rem;
        font-weight: 700;
        color: #f8fafc;
        margin: 0;
    }
    .hero-sub {
        font-size: 0.92rem;
        color: #94a3b8;
        margin-top: 0.3rem;
        margin-bottom: 0;
    }
    .window-card {
        background: #0f172a;
        border-left: 5px solid #22c55e;
        border-top: 1px solid #1e293b;
        border-right: 1px solid #1e293b;
        border-bottom: 1px solid #1e293b;
        border-radius: 10px;
        padding: 1rem 1.25rem;
        margin-bottom: 1rem;
    }
    .kpi-card {
        background: #0f172a;
        border: 1px solid #1e293b;
        border-radius: 12px;
        padding: 0.95rem 1.1rem;
    }
    .kpi-label {
        font-size: 0.78rem;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #94a3b8;
        margin-bottom: 0.25rem;
    }
    .kpi-value {
        font-size: 1.45rem;
        font-weight: 700;
        color: #f8fafc;
    }
    .kpi-sub {
        font-size: 0.82rem;
        color: #cbd5e1;
        margin-top: 0.2rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def deg_to_compass(deg: float) -> str:
    if pd.isna(deg):
        return "-"
    dirs = [
        "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
        "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
    ]
    ix = int((float(deg) + 11.25) // 22.5) % 16
    return dirs[ix]


def get_databricks_token() -> str | None:
    try:
        if "DATABRICKS_TOKEN" in st.secrets:
            return st.secrets["DATABRICKS_TOKEN"]
    except Exception:
        pass
    return os.getenv("DATABRICKS_TOKEN")


@st.cache_data(ttl=1800, show_spinner="Querying Databricks Gold tables...")
def load_live_databricks() -> tuple[pd.DataFrame, pd.DataFrame]:
    from databricks import sql

    token = get_databricks_token()
    if not token:
        raise RuntimeError("DATABRICKS_TOKEN not configured for live warehouse query.")

    with sql.connect(server_hostname=HOST, http_path=HTTP_PATH, access_token=token) as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM workspace.default.dim_launch_spots ORDER BY spot_name")
            spots = cursor.fetchall_arrow().to_pandas()
            cursor.execute(
                """
                SELECT *
                FROM workspace.default.fct_marine_forecasts
                ORDER BY spot_id, forecast_time_sast
                """
            )
            forecasts = cursor.fetchall_arrow().to_pandas()
    return spots, forecasts


@st.cache_data(ttl=600)
def load_snapshot() -> tuple[pd.DataFrame, pd.DataFrame]:
    spots_path = DATA_DIR / "dim_launch_spots.parquet"
    forecasts_path = DATA_DIR / "fct_marine_forecasts.parquet"
    if not spots_path.exists() or not forecasts_path.exists():
        return pd.DataFrame(), pd.DataFrame()
    return pd.read_parquet(spots_path), pd.read_parquet(forecasts_path)


def prepare_data(spots: pd.DataFrame, forecasts: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = forecasts.copy()
    ts = pd.to_datetime(df["forecast_time_sast"])
    if getattr(ts.dt, "tz", None) is not None:
        ts = ts.dt.tz_localize(None)
    df["forecast_time_sast"] = ts
    df["wind_speed_kmh"] = (df["wind_speed_kn"] * 1.852).round(1)
    df["wind_gusts_kmh"] = (df["wind_gusts_kn"] * 1.852).round(1)
    df["wind_compass"] = df["wind_direction_deg"].apply(deg_to_compass)
    df["wave_compass"] = df["wave_direction_deg"].apply(deg_to_compass)
    df["date_str"] = df["forecast_time_sast"].dt.strftime("%a %d %b")
    return spots, df


def get_current_spot_conditions(spots: pd.DataFrame, forecasts: pd.DataFrame) -> pd.DataFrame:
    now_sast = datetime.now(SAST).replace(tzinfo=None)
    rows = []
    for _, spot in spots.iterrows():
        spot_fc = forecasts[forecasts["spot_id"] == spot["spot_id"]].sort_values("forecast_time_sast")
        if spot_fc.empty:
            continue
        upcoming = spot_fc[spot_fc["forecast_time_sast"] >= now_sast - pd.Timedelta(hours=1)]
        current_row = upcoming.iloc[0] if not upcoming.empty else spot_fc.iloc[-1]
        merged = {**spot.to_dict(), **current_row.to_dict()}
        rows.append(merged)
    return pd.DataFrame(rows)


def build_western_cape_map(current_df: pd.DataFrame) -> folium.Map:
    center_lat = current_df["latitude"].mean()
    center_lon = current_df["longitude"].mean()

    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=10,
        tiles="OpenStreetMap",
        control_scale=True,
    )

    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri",
        name="Satellite",
        overlay=False,
        control=True,
        show=False,
    ).add_to(m)

    sw = [current_df["latitude"].min() - 0.08, current_df["longitude"].min() - 0.12]
    ne = [current_df["latitude"].max() + 0.08, current_df["longitude"].max() + 0.12]
    m.fit_bounds([sw, ne])

    for _, row in current_df.iterrows():
        status = row["kayak_status"]
        style = STATUS_STYLES.get(status, STATUS_STYLES["CAUTION - Marginal"])
        reason = row.get("status_reason")

        reason_html = ""
        if status != "GO - Ideal" and pd.notna(reason) and str(reason).strip():
            reason_html = f"""
            <div style="
                font-size:10px;
                margin-top:4px;
                padding-top:3px;
                border-top:1px solid rgba(255,255,255,0.28);
                font-weight:600;
                color:#fef3c7;
            ">
                ⚠️ {reason}
            </div>
            """

        folium.CircleMarker(
            location=[row["latitude"], row["longitude"]],
            radius=7,
            color="#ffffff",
            weight=2,
            fill=True,
            fill_color=style["bg"],
            fill_opacity=1.0,
            tooltip=row["spot_id"],
        ).add_to(m)

        card_html = f"""
        <div style="
            background: {style['bg']};
            border: 2px solid {style['border']};
            border-radius: 8px;
            padding: 6px 9px;
            color: #ffffff;
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            box-shadow: 0 4px 12px rgba(0,0,0,0.35);
            width: 204px;
            cursor: pointer;
            line-height: 1.25;
        ">
            <div style="display:flex; justify-content:space-between; align-items:center; font-weight:700; font-size:12px;">
                <span>{row['spot_name']}</span>
                <span style="background:rgba(0,0,0,0.28); padding:1px 5px; border-radius:4px; font-size:10px;">
                    {style['short']}
                </span>
            </div>
            <div style="font-size:11px; margin-top:4px; opacity:0.96;">
                🌊 {row['swell_wave_height_m']:.1f}m @ {row['swell_wave_period_s']:.0f}s
                 | 
                🌡️ {row['sea_surface_temp_c']:.1f}°C
            </div>
            <div style="font-size:11px; margin-top:2px; opacity:0.96;">
                💨 {row['wind_speed_kmh']:.0f} km/h {row['wind_compass']}
            </div>
            {reason_html}
        </div>
        """

        folium.Marker(
            location=[row["latitude"], row["longitude"]],
            tooltip=row["spot_id"],
            icon=folium.DivIcon(
                icon_size=(208, 88),
                icon_anchor=(-10, 36),
                html=card_html,
            ),
        ).add_to(m)

    folium.LayerControl(position="topright").add_to(m)
    return m


def find_best_launch_window(spot_df: pd.DataFrame) -> dict | None:
    now_sast = datetime.now(SAST).replace(tzinfo=None)
    future = spot_df[spot_df["forecast_time_sast"] >= now_sast].copy()
    if future.empty:
        future = spot_df.copy()

    daylight = future[(future["forecast_hour"] >= 5) & (future["forecast_hour"] <= 18)].copy()
    target = daylight if not daylight.empty else future

    go_rows = target[target["kayak_status"] == "GO - Ideal"]
    chosen_status = "GO - Ideal"
    if go_rows.empty:
        go_rows = target[target["kayak_status"] == "CAUTION - Marginal"]
        chosen_status = "CAUTION - Marginal"
    if go_rows.empty:
        return None

    go_rows = go_rows.sort_values("forecast_time_sast").copy()
    go_rows["gap"] = go_rows["forecast_time_sast"].diff() > pd.Timedelta(hours=1)
    go_rows["window_id"] = go_rows["gap"].cumsum()

    first_window = go_rows[go_rows["window_id"] == go_rows["window_id"].iloc[0]]
    start_ts = first_window["forecast_time_sast"].iloc[0]
    end_ts = first_window["forecast_time_sast"].iloc[-1] + pd.Timedelta(hours=1)

    return {
        "status": chosen_status,
        "start": start_ts.strftime("%a %d %b, %H:%M"),
        "end": end_ts.strftime("%H:%M SAST"),
        "avg_swell": first_window["swell_wave_height_m"].mean(),
        "avg_period": first_window["swell_wave_period_s"].mean(),
        "avg_wind": first_window["wind_speed_kmh"].mean(),
        "wind_dir": first_window["wind_compass"].mode().iloc[0],
        "avg_sst": first_window["sea_surface_temp_c"].mean(),
    }


def render_spot_detail(spot_row: pd.Series, spot_df: pd.DataFrame) -> None:
    if st.button("← Back to All Western Cape Spots", type="secondary"):
        st.session_state.selected_spot_id = None
        st.rerun()

    status = spot_row["kayak_status"]
    style = STATUS_STYLES.get(status, STATUS_STYLES["CAUTION - Marginal"])

    st.markdown(
        f"""
        <div class="hero-header">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                <div>
                    <p class="hero-title">{spot_row['spot_name']}</p>
                    <p class="hero-sub">{spot_row['coastline_region']}  •  {spot_row['latitude']:.4f}°S, {spot_row['longitude']:.4f}°E</p>
                </div>
                <div style="background:{style['bg']}; border:1px solid {style['border']}; color:#fff; padding:8px 16px; border-radius:999px; font-weight:700; font-size:0.95rem;">
                    Current Status: {status}
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Current KPIs
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">Swell Height & Period</div>
                <div class="kpi-value">{spot_row['swell_wave_height_m']:.2f} m</div>
                <div class="kpi-sub">Period: {spot_row['swell_wave_period_s']:.1f} s  |  Total Wave: {spot_row['wave_height_m']:.2f} m</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">Wind Speed & Direction</div>
                <div class="kpi-value">{spot_row['wind_speed_kmh']:.1f} km/h {spot_row['wind_compass']}</div>
                <div class="kpi-sub">Gusts: {spot_row['wind_gusts_kmh']:.1f} km/h ({int(spot_row['wind_direction_deg'])}°)</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c3:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">Sea Surface Temp</div>
                <div class="kpi-value">{spot_row['sea_surface_temp_c']:.1f} °C</div>
                <div class="kpi-sub">Target: 14–18°C Yellowtail / 12–15°C Snoek</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c4:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">Air Temp & Rain</div>
                <div class="kpi-value">{spot_row['air_temp_c']:.1f} °C</div>
                <div class="kpi-sub">Precipitation Probability: {int(spot_row['precip_prob_pct'])}%</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.write("")

    # Best Launch Window Banner
    best_win = find_best_launch_window(spot_df)
    if best_win:
        win_color = "#22c55e" if best_win["status"] == "GO - Ideal" else "#f59e0b"
        st.markdown(
            f"""
            <div class="window-card" style="border-left-color:{win_color};">
                <div style="font-size:0.8rem; text-transform:uppercase; letter-spacing:0.05em; color:{win_color}; font-weight:700;">
                    Next Recommended Launch Window ({best_win['status']})
                </div>
                <div style="font-size:1.1rem; font-weight:600; color:#f8fafc; margin-top:4px;">
                    {best_win['start']} – {best_win['end']}
                </div>
                <div style="font-size:0.9rem; color:#cbd5e1; margin-top:3px;">
                    Avg Swell: <b>{best_win['avg_swell']:.2f} m @ {best_win['avg_period']:.1f} s</b>  • 
                    Avg Wind: <b>{best_win['avg_wind']:.1f} km/h {best_win['wind_dir']}</b>  • 
                    Water Temp: <b>{best_win['avg_sst']:.1f} °C</b>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.warning("No ideal or marginal daylight launch windows forecast in the current horizon.")

    # Date filter
    available_dates = ["All Forecast Days"] + list(spot_df["date_str"].unique())
    selected_date = st.selectbox("Filter Forecast Horizon", available_dates, index=0)
    plot_df = spot_df if selected_date == "All Forecast Days" else spot_df[spot_df["date_str"] == selected_date]

    # Chart 1: Hourly Swell Height & Swell Period
    fig_swell = make_subplots(specs=[[{"secondary_y": True}]])
    fig_swell.add_trace(
        go.Bar(
            x=plot_df["forecast_time_sast"],
            y=plot_df["swell_wave_height_m"],
            name="Swell Height (m)",
            marker_color="rgba(56, 189, 248, 0.72)",
        ),
        secondary_y=False,
    )
    fig_swell.add_trace(
        go.Scatter(
            x=plot_df["forecast_time_sast"],
            y=plot_df["swell_wave_period_s"],
            name="Swell Period (s)",
            mode="lines+markers",
            line=dict(color="#f59e0b", width=2.5),
            marker=dict(size=5),
        ),
        secondary_y=True,
    )
    fig_swell.add_hline(
        y=1.5,
        line_dash="dash",
        line_color="#ef4444",
        annotation_text="Max Kayak Swell Limit (1.5 m)",
        annotation_position="top left",
        secondary_y=False,
    )
    fig_swell.update_layout(
        title="Hourly Swell Height (m) & Swell Period (s)",
        template="plotly_dark",
        height=340,
        margin=dict(l=20, r=20, t=45, b=20),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hovermode="x unified",
    )
    fig_swell.update_yaxes(title_text="Swell Height (m)", secondary_y=False)
    fig_swell.update_yaxes(title_text="Swell Period (s)", secondary_y=True)
    st.plotly_chart(fig_swell, use_container_width=True)

    # Chart 2: Hourly Wind Speed, Gusts & Direction
    step = max(1, len(plot_df) // 18)
    dir_labels = [
        row["wind_compass"] if idx % step == 0 else ""
        for idx, (_, row) in enumerate(plot_df.iterrows())
    ]

    fig_wind = go.Figure()
    fig_wind.add_trace(
        go.Scatter(
            x=plot_df["forecast_time_sast"],
            y=plot_df["wind_speed_kmh"],
            name="Wind Speed (km/h)",
            mode="lines+markers+text",
            text=dir_labels,
            textposition="top center",
            textfont=dict(size=10, color="#e2e8f0"),
            fill="tozeroy",
            fillcolor="rgba(34, 197, 94, 0.16)",
            line=dict(color="#22c55e", width=2.5),
        )
    )
    fig_wind.add_trace(
        go.Scatter(
            x=plot_df["forecast_time_sast"],
            y=plot_df["wind_gusts_kmh"],
            name="Wind Gusts (km/h)",
            mode="lines",
            line=dict(color="#94a3b8", width=1.8, dash="dot"),
        )
    )
    fig_wind.add_hline(
        y=28.0,
        line_dash="dash",
        line_color="#ef4444",
        annotation_text="Max Kayak Wind Limit (~28 km/h / 15 kt)",
        annotation_position="top left",
    )
    fig_wind.update_layout(
        title="Hourly Wind Speed (km/h), Gusts (km/h) & Cardinal Direction",
        template="plotly_dark",
        height=340,
        margin=dict(l=20, r=20, t=45, b=20),
        yaxis_title="Speed (km/h)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hovermode="x unified",
    )
    st.plotly_chart(fig_wind, use_container_width=True)

    # Chart 3: Sea Surface Temp vs Air Temp
    fig_temp = go.Figure()
    fig_temp.add_trace(
        go.Scatter(
            x=plot_df["forecast_time_sast"],
            y=plot_df["sea_surface_temp_c"],
            name="Sea Surface Temp (°C)",
            mode="lines+markers",
            line=dict(color="#06b6d4", width=3),
            marker=dict(size=5),
        )
    )
    fig_temp.add_trace(
        go.Scatter(
            x=plot_df["forecast_time_sast"],
            y=plot_df["air_temp_c"],
            name="Air Temp (°C)",
            mode="lines",
            line=dict(color="#f97316", width=2.2),
        )
    )
    fig_temp.update_layout(
        title="Hourly Sea Surface Temperature (°C) & Air Temperature (°C)",
        template="plotly_dark",
        height=310,
        margin=dict(l=20, r=20, t=45, b=20),
        yaxis_title="Temperature (°C)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hovermode="x unified",
    )
    st.plotly_chart(fig_temp, use_container_width=True)

    # Hourly Schedule Table
    st.subheader("Hourly Marine Breakdown")
    table_df = plot_df[
        [
            "forecast_time_sast",
            "kayak_status",
            "swell_wave_height_m",
            "swell_wave_period_s",
            "wave_height_m",
            "wind_speed_kmh",
            "wind_gusts_kmh",
            "wind_compass",
            "sea_surface_temp_c",
            "air_temp_c",
            "precip_prob_pct",
        ]
    ].copy()
    table_df["forecast_time_sast"] = table_df["forecast_time_sast"].dt.strftime("%a %d %b %H:%M")
    table_df.columns = [
        "Time (SAST)",
        "Status",
        "Swell (m)",
        "Period (s)",
        "Total Wave (m)",
        "Wind (km/h)",
        "Gusts (km/h)",
        "Dir",
        "Sea Temp (°C)",
        "Air Temp (°C)",
        "Rain (%)",
    ]
    st.dataframe(table_df, use_container_width=True, hide_index=True)


def main() -> None:
    if "selected_spot_id" not in st.session_state:
        st.session_state.selected_spot_id = None

    with st.sidebar:
        st.header("Data Source")
        use_live = st.toggle("Query Databricks Live (slower cold start)", value=False)
        if st.button("Refresh Data Cache"):
            st.cache_data.clear()
            st.rerun()

    spots_raw, forecasts_raw = pd.DataFrame(), pd.DataFrame()
    source_label = "Gold Parquet Snapshot (Automated Daily CI/CD)"

    if use_live:
        try:
            spots_raw, forecasts_raw = load_live_databricks()
            source_label = "Databricks SQL Warehouse (Live)"
        except Exception as exc:
            st.warning(f"Live Databricks warehouse unavailable ({exc}). Falling back to Gold snapshot.")
            spots_raw, forecasts_raw = load_snapshot()
    else:
        spots_raw, forecasts_raw = load_snapshot()
        if spots_raw.empty or forecasts_raw.empty:
            spots_raw, forecasts_raw = load_live_databricks()
            source_label = "Databricks SQL Warehouse (Live)"

    if spots_raw.empty or forecasts_raw.empty:
        st.error("No Gold forecast data found. Run `python scripts/export_gold_snapshot.py` first.")
        return

    spots, forecasts = prepare_data(spots_raw, forecasts_raw)
    current_df = get_current_spot_conditions(spots, forecasts)

    # Drill-down view if a spot is selected
    if st.session_state.selected_spot_id:
        selected_id = st.session_state.selected_spot_id
        spot_match = current_df[current_df["spot_id"] == selected_id]
        if not spot_match.empty:
            spot_row = spot_match.iloc[0]
            spot_fc = forecasts[forecasts["spot_id"] == selected_id].sort_values("forecast_time_sast")
            render_spot_detail(spot_row, spot_fc)
            return

    # Landing Map View
    last_ingested = pd.to_datetime(forecasts["ingested_at_utc"]).max()
    last_ingested_sast = (
        last_ingested.tz_localize("UTC").tz_convert(SAST).strftime("%d %b %Y %H:%M SAST")
        if last_ingested.tzinfo is None
        else last_ingested.tz_convert(SAST).strftime("%d %b %Y %H:%M SAST")
    )

    st.markdown(
        f"""
        <div class="hero-header">
            <p class="hero-title">🛶 Western Cape Kayak Fishing Conditions</p>
            <p class="hero-sub">
                Click any launch spot badge on the map (or select a spot below) to inspect hourly swell, wind, and sea surface temperature forecasts.
                <br><span style="font-size:0.8rem; color:#64748b;">Source: {source_label}  |  Last Pipeline Run: {last_ingested_sast}</span>
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Quick-select spot buttons (instant touch/click drill-down alongside map)
    cols = st.columns(len(current_df))
    for idx, (_, row) in enumerate(current_df.iterrows()):
        style = STATUS_STYLES.get(row["kayak_status"], STATUS_STYLES["CAUTION - Marginal"])
        with cols[idx]:
            if st.button(
                f"{style['dot']} {row['spot_name']}",
                key=f"btn_{row['spot_id']}",
                use_container_width=True,
            ):
                st.session_state.selected_spot_id = row["spot_id"]
                st.rerun()

    # Zoomed-in Interactive Western Cape Map
    cape_map = build_western_cape_map(current_df)
    map_state = st_folium(
        cape_map,
        height=590,
        use_container_width=True,
        returned_objects=["last_object_clicked_tooltip"],
    )

    clicked_spot_id = map_state.get("last_object_clicked_tooltip") if map_state else None
    if clicked_spot_id and clicked_spot_id in set(current_df["spot_id"]):
        st.session_state.selected_spot_id = clicked_spot_id
        st.rerun()


if __name__ == "__main__":
    main()