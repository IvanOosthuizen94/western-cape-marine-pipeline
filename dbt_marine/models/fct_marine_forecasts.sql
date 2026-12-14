WITH base AS (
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
        round(wind_speed_kn * 1.852, 1) AS wind_speed_kmh,
        wind_direction_deg,
        round(wind_gusts_kn, 1) AS wind_gusts_kn,
        round(wind_gusts_kn * 1.852, 1) AS wind_gusts_kmh,
        precip_prob_pct,
        round(air_temp_c, 1) AS air_temp_c,
        ingested_at_utc
    FROM {{ source('silver', 'silver_marine_weather') }}
    WHERE forecast_time_sast >= current_timestamp() - interval 2 hours
),

classified AS (
    SELECT
        *,
        CASE
            WHEN wind_speed_kmh <= 22.2
             AND wind_gusts_kmh <= 29.6
             AND swell_wave_height_m <= 1.5
                THEN 'GO - Ideal'
            WHEN wind_speed_kmh <= 29.6
             AND wind_gusts_kmh <= 40.7
             AND swell_wave_height_m <= 2.0
                THEN 'CAUTION - Marginal'
            ELSE 'NO-GO - Unsafe'
        END AS kayak_status
    FROM base
)

SELECT
    forecast_sk,
    spot_id,
    spot_name,
    forecast_time_sast,
    forecast_date,
    forecast_hour,
    wave_height_m,
    wave_direction_deg,
    wave_period_s,
    swell_wave_height_m,
    swell_wave_period_s,
    sea_surface_temp_c,
    wind_speed_kn,
    wind_direction_deg,
    wind_gusts_kn,
    precip_prob_pct,
    air_temp_c,
    kayak_status,
    CASE
        WHEN kayak_status = 'CAUTION - Marginal' THEN
            concat_ws(
                ' • ',
                CASE WHEN wind_speed_kmh > 22.2 THEN 'High Wind Speeds' END,
                CASE WHEN wind_gusts_kmh > 29.6 THEN 'High Gusts Speed Warning' END,
                CASE WHEN swell_wave_height_m > 1.5 THEN 'High Swell Warning' END
            )
        WHEN kayak_status = 'NO-GO - Unsafe' THEN
            concat_ws(
                ' • ',
                CASE WHEN wind_speed_kmh > 29.6 THEN 'High Wind Speeds' END,
                CASE WHEN wind_gusts_kmh > 40.7 THEN 'High Gusts Speed Warning' END,
                CASE WHEN swell_wave_height_m > 2.0 THEN 'High Swell Warning' END
            )
        ELSE NULL
    END AS status_reason,
    ingested_at_utc
FROM classified