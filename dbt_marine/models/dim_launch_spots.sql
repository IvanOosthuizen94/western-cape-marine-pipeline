SELECT DISTINCT
    spot_id,
    spot_name,
    latitude,
    longitude,
    CASE
        WHEN spot_id IN ('melkbosstrand', 'three_anchor_bay') THEN 'Atlantic Seaboard / West Coast'
        WHEN spot_id = 'buffels_bay' THEN 'Cape Point / False Bay South'
        ELSE 'False Bay'
    END AS coastline_region
FROM {{ source('silver', 'silver_marine_weather') }}