# Databricks notebook source
# MAGIC %pip install azure-storage-blob
# MAGIC

# COMMAND ----------

import json
from datetime import datetime, timezone
import os
from azure.storage.blob import BlobServiceClient
from pyspark.sql import functions as F
from pyspark.sql.types import DoubleType, TimestampType

# 1. Pull today's raw Bronze JSON from Azure ADLS Gen2
storage_account = "stcapemarineweather"
storage_key = os.environ["AZURE_STORAGE_KEY"]
conn_str = f"DefaultEndpointsProtocol=https;AccountName={storage_account};AccountKey={storage_key};EndpointSuffix=core.windows.net"

today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
blob_path = f"bronze/{today_str}/marine_weather.json"

blob_service = BlobServiceClient.from_connection_string(conn_str)
blob_client = blob_service.get_blob_client(container="marine-data", blob=blob_path)
raw_data = json.loads(blob_client.download_blob().readall().decode("utf-8"))

# 2. Flatten nested hourly arrays into tabular rows
rows = []
for spot in raw_data:
    m_hourly = spot["marine"]["hourly"]
    w_hourly = spot["weather"]["hourly"]
    times = m_hourly["time"]

    for i, ts in enumerate(times):
        rows.append({
            "spot_id": spot["spot_id"],
            "spot_name": spot["spot_name"],
            "latitude": float(spot["latitude"]),
            "longitude": float(spot["longitude"]),
            "ingested_at_utc": spot["ingested_at_utc"],
            "forecast_time_sast": ts,
            "wave_height_m": m_hourly["wave_height"][i],
            "wave_direction_deg": m_hourly["wave_direction"][i],
            "wave_period_s": m_hourly["wave_period"][i],
            "swell_wave_height_m": m_hourly["swell_wave_height"][i],
            "swell_wave_period_s": m_hourly["swell_wave_period"][i],
            "sea_surface_temp_c": m_hourly["sea_surface_temperature"][i],
            "wind_speed_kn": w_hourly["wind_speed_10m"][i],
            "wind_direction_deg": w_hourly["wind_direction_10m"][i],
            "wind_gusts_kn": w_hourly["wind_gusts_10m"][i],
            "precip_prob_pct": w_hourly["precipitation_probability"][i],
            "air_temp_c": w_hourly["temperature_2m"][i],
        })

df_raw = spark.createDataFrame(rows)

# 3. Clean types & compute Western Cape kayak suitability status
df_silver = (
    df_raw
    .withColumn("forecast_time_sast", F.to_timestamp("forecast_time_sast"))
    .withColumn("ingested_at_utc", F.to_timestamp("ingested_at_utc"))
    .withColumn("wave_height_m", F.col("wave_height_m").cast(DoubleType()))
    .withColumn("swell_wave_height_m", F.col("swell_wave_height_m").cast(DoubleType()))
    .withColumn("swell_wave_period_s", F.col("swell_wave_period_s").cast(DoubleType()))
    .withColumn("wind_speed_kn", F.col("wind_speed_kn").cast(DoubleType()))
    .withColumn("wind_gusts_kn", F.col("wind_gusts_kn").cast(DoubleType()))
    .withColumn(
        "kayak_status",
        F.when(
            (F.col("wind_speed_kn") <= 12) &
            (F.col("wind_gusts_kn") <= 16) &
            (F.col("swell_wave_height_m") <= 1.5),
            F.lit("GO - Ideal")
        ).when(
            (F.col("wind_speed_kn") <= 16) &
            (F.col("wind_gusts_kn") <= 22) &
            (F.col("swell_wave_height_m") <= 2.0),
            F.lit("CAUTION - Marginal")
        ).otherwise(F.lit("NO-GO - Unsafe"))
    )
)

# 4. Write to a managed Delta table in Unity Catalog
df_silver.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable("workspace.default.silver_marine_weather")

print(f"Saved {df_silver.count()} hourly rows to workspace.default.silver_marine_weather")
display(df_silver.limit(10))