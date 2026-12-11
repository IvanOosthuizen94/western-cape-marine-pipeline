import os
import json
from datetime import datetime, timezone
import requests
from azure.storage.blob import BlobServiceClient

LAUNCH_SPOTS = [
    {"spot_id": "melkbosstrand", "name": "Melkbosstrand", "lat": -33.7267, "lon": 18.4394},
    {"spot_id": "three_anchor_bay", "name": "Three Anchor Bay", "lat": -33.9061, "lon": 18.3967},
    {"spot_id": "buffels_bay", "name": "Buffels Bay (Cape Point)", "lat": -34.3183, "lon": 18.4628},
    {"spot_id": "fish_hoek", "name": "Fish Hoek", "lat": -34.1369, "lon": 18.4319},
    {"spot_id": "gordons_bay", "name": "Gordon's Bay", "lat": -34.1625, "lon": 18.8617},
]

def fetch_spot_data(spot: dict) -> dict:
    marine_url = "https://marine-api.open-meteo.com/v1/marine"
    marine_params = {
        "latitude": spot["lat"],
        "longitude": spot["lon"],
        "hourly": "wave_height,wave_direction,wave_period,swell_wave_height,swell_wave_period,sea_surface_temperature",
        "timezone": "Africa/Johannesburg",
        "forecast_days": 3,
    }

    weather_url = "https://api.open-meteo.com/v1/forecast"
    weather_params = {
        "latitude": spot["lat"],
        "longitude": spot["lon"],
        "hourly": "wind_speed_10m,wind_direction_10m,wind_gusts_10m,precipitation_probability,temperature_2m",
        "wind_speed_unit": "kn",
        "timezone": "Africa/Johannesburg",
        "forecast_days": 3,
    }

    marine_resp = requests.get(marine_url, params=marine_params, timeout=30)
    marine_resp.raise_for_status()

    weather_resp = requests.get(weather_url, params=weather_params, timeout=30)
    weather_resp.raise_for_status()

    return {
        "spot_id": spot["spot_id"],
        "spot_name": spot["name"],
        "latitude": spot["lat"],
        "longitude": spot["lon"],
        "ingested_at_utc": datetime.now(timezone.utc).isoformat(),
        "marine": marine_resp.json(),
        "weather": weather_resp.json(),
    }

def main():
    conn_str = os.environ["AZURE_STORAGE_CONNECTION_STRING"]
    container_name = "marine-data"

    payload = [fetch_spot_data(spot) for spot in LAUNCH_SPOTS]

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    blob_path = f"bronze/{today_str}/marine_weather.json"

    blob_service = BlobServiceClient.from_connection_string(conn_str)
    container_client = blob_service.get_container_client(container_name)
    container_client.upload_blob(
        name=blob_path,
        data=json.dumps(payload, indent=2),
        overwrite=True,
    )
    print(f"Successfully uploaded {blob_path} ({len(payload)} spots)")

if __name__ == "__main__":
    main()