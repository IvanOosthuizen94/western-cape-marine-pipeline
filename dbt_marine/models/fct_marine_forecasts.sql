SELECT
    md5(concat(spot_id, '|', cast(forecast_time_sast as string))) AS forecast_sk,
    spot_id,
    spot_name,
    forecast_time_sast,
    date(forecast_time_sast) AS forecast_date,
    hour(forecast_time_sast) AS forecast_hour,
    round(wave_height_m, 2) AS wave_height_m,
    wave_direction_deg,
    round(wave_period_s, 1) AS wave_period_s,
    round(swell_wave_height_m, 2) AS swell_wave_height_m,
    round(swell_wave_period_s, 1) AS swell_wave_period_s,
    round(sea_surface_temp_c, 1) AS sea_surface_temp_c,
    round(wind_speed_kn, 1) AS wind_speed_kn,
    wind_direction_deg,
    round(wind_gusts_kn, 1) AS wind_gusts_kn,
    precip_prob_pct,
    round(air_temp_c, 1) AS air_temp_c,
    kayak_status,
    ingested_at_utc
FROM {{ source('silver', 'silver_marine_weather') }}
WHERE forecast_time_sast >= current_timestamp() - interval 2 hours