import streamlit as st
import plotly.graph_objects as go
import requests
import pandas as pd
import base64
from pathlib import Path
from datetime import date, timedelta

st.set_page_config(
    page_title="Historical Weather Explorer",
    layout="wide",
)

# --- Custom CSS: water droplets on gray car hood sidebar ---
img_path = Path(__file__).parent / "rain drops on car.jpeg"
img_base64 = base64.b64encode(img_path.read_bytes()).decode()

st.markdown(f"""
<style>
[data-testid="stSidebar"] {{
    background-image:
        linear-gradient(rgba(0,0,0,0.35), rgba(0,0,0,0.35)),
        url('data:image/jpeg;base64,{img_base64}');
    background-size: contain;
    background-position: top center;
    background-repeat: repeat;
}}

/* Keep sidebar text readable over the photo */
[data-testid="stSidebar"] [data-testid="stMarkdown"],
[data-testid="stSidebar"] .stTextInput label,
[data-testid="stSidebar"] .stDateInput label,
[data-testid="stSidebar"] h1 {{
    color: #ffffff !important;
    text-shadow: 0 1px 4px rgba(0,0,0,0.7);
}}

[data-testid="stSidebar"] .stTextInput input {{
    background: rgba(255,255,255,0.15);
    border: 1px solid rgba(255,255,255,0.3);
    color: #ffffff;
    backdrop-filter: blur(4px);
}}

[data-testid="stSidebar"] .stDateInput input {{
    background: rgba(255,255,255,0.15);
    border: 1px solid rgba(255,255,255,0.3);
    color: #ffffff;
    backdrop-filter: blur(4px);
}}
</style>
""", unsafe_allow_html=True)

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
MAX_DATE_RANGE_DAYS = 120
DATA_DELAY_DAYS = 5


@st.cache_data(ttl=3600)
def geocode_zip(zip_code: str):
    try:
        resp = requests.get(
            GEOCODING_URL,
            params={"name": zip_code, "count": 1, "countryCode": "US", "language": "en"},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as e:
        return None, f"Network error during geocoding: {e}"

    if "results" not in data or len(data["results"]) == 0:
        return None, f"Could not find a location for zip code {zip_code}. Please check and try again."

    result = data["results"][0]
    return {
        "name": result.get("name", "Unknown"),
        "state": result.get("admin1", ""),
        "latitude": result["latitude"],
        "longitude": result["longitude"],
    }, None


@st.cache_data(ttl=3600)
def fetch_weather(lat: float, lon: float, start: str, end: str):
    try:
        resp = requests.get(
            ARCHIVE_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "start_date": start,
                "end_date": end,
                "daily": "precipitation_sum",
                "hourly": "temperature_2m",
                "temperature_unit": "fahrenheit",
                "precipitation_unit": "inch",
                "timezone": "auto",
            },
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as e:
        return None, None, f"Network error fetching weather data: {e}"

    if data.get("error"):
        return None, None, f"API error: {data.get('reason', 'Unknown error')}"

    daily = data.get("daily", {})
    daily_df = pd.DataFrame({
        "Date": pd.to_datetime(daily["time"]),
        "Precipitation (in)": daily["precipitation_sum"],
    })

    hourly = data.get("hourly", {})
    hourly_df = pd.DataFrame({
        "datetime": pd.to_datetime(hourly["time"]),
        "temperature": hourly["temperature_2m"],
    })
    # Keep only every-2-hour readings (0, 2, 4, ..., 22)
    hourly_df = hourly_df[hourly_df["datetime"].dt.hour % 2 == 0].reset_index(drop=True)

    return daily_df, hourly_df, None


def create_temp_chart(hourly_df: pd.DataFrame, location_name: str) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=hourly_df["datetime"],
        y=hourly_df["temperature"],
        mode="lines",
        name="Temperature",
        line=dict(color="#FF6B6B", width=1.5),
    ))
    fig.update_layout(
        title=f"Temperature (every 2 hours) — {location_name}",
        xaxis_title="Date",
        yaxis_title="Temperature (°F)",
        hovermode="x unified",
        template="plotly_white",
    )
    return fig


def create_precip_chart(daily_df: pd.DataFrame, location_name: str) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=daily_df["Date"],
        y=daily_df["Precipitation (in)"],
        name="Precipitation",
        marker_color="#45B7D1",
    ))
    fig.update_layout(
        title=f"Daily Precipitation — {location_name}",
        xaxis_title="Date",
        yaxis_title="Precipitation (inches)",
        hovermode="x unified",
        template="plotly_white",
    )
    return fig


# --- Sidebar ---
st.sidebar.title("Historical Weather Explorer")
st.sidebar.markdown("Enter a US zip code and date range to view historical weather data.")

zip_code = st.sidebar.text_input("US Zip Code", placeholder="e.g. 10001")

today = date.today()
max_end = today - timedelta(days=DATA_DELAY_DAYS)
default_start = max_end - timedelta(days=30)

start_date = st.sidebar.date_input("Start Date", value=default_start, max_value=max_end)
end_date = st.sidebar.date_input("End Date", value=max_end, max_value=max_end)

search_clicked = st.sidebar.button("Get Weather Data", type="primary", use_container_width=True)

# --- Main Area ---
if not search_clicked:
    st.title("Historical Weather Explorer")
    st.markdown(
        "Use the sidebar to enter a **US zip code** and select a **date range** (up to 120 days). "
        "Click **Get Weather Data** to view temperature and precipitation charts."
    )
else:
    # Validate zip code
    if not zip_code or not zip_code.isdigit() or len(zip_code) != 5:
        st.error("Please enter a valid 5-digit US zip code.")
    elif start_date >= end_date:
        st.error("Start date must be before end date.")
    elif (end_date - start_date).days > MAX_DATE_RANGE_DAYS:
        st.error(f"Date range cannot exceed {MAX_DATE_RANGE_DAYS} days.")
    else:
        # Geocode
        with st.spinner("Looking up location..."):
            location, geo_err = geocode_zip(zip_code)

        if geo_err:
            st.error(geo_err)
        else:
            location_name = f"{location['name']}, {location['state']}"
            st.info(f"Showing weather for **{location_name}** ({location['latitude']:.2f}, {location['longitude']:.2f})")

            # Fetch weather
            start_str = start_date.strftime("%Y-%m-%d")
            end_str = end_date.strftime("%Y-%m-%d")

            with st.spinner("Fetching historical weather data..."):
                daily_df, hourly_df, weather_err = fetch_weather(
                    location["latitude"], location["longitude"], start_str, end_str
                )

            if weather_err:
                st.error(weather_err)
            else:
                # Temperature (2-hour intervals over the full date range)
                fig_temp = create_temp_chart(hourly_df, location_name)
                st.plotly_chart(fig_temp, use_container_width=True)

                # Precipitation
                fig_precip = create_precip_chart(daily_df, location_name)
                st.plotly_chart(fig_precip, use_container_width=True)

                # Raw data
                with st.expander("View Raw Data"):
                    st.dataframe(hourly_df.rename(columns={"datetime": "Date/Time", "temperature": "Temperature (°F)"}), use_container_width=True)
