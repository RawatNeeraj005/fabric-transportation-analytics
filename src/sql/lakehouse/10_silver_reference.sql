-- =============================================================================
-- 10_silver_reference.sql
-- Bronze -> Silver for reference and enrichment feeds.
-- Pattern: latest record per natural key, MERGE (upsert); reference data also
-- deletes keys that disappeared from the source (WHEN NOT MATCHED BY SOURCE).
-- =============================================================================

MERGE INTO silver_zone t
USING (
    SELECT location_id, borough, zone_name, service_zone
    FROM (
        SELECT TRY_CAST(LocationID AS INT) AS location_id,
               TRIM(Borough)               AS borough,
               TRIM(Zone)                  AS zone_name,
               TRIM(service_zone)          AS service_zone,
               ROW_NUMBER() OVER (PARTITION BY LocationID ORDER BY _ingested_at DESC) AS rn
        FROM bronze_taxi_zone_lookup
    ) z
    WHERE rn = 1 AND location_id IS NOT NULL
) s
ON t.location_id = s.location_id
WHEN MATCHED AND (t.borough <> s.borough OR t.zone_name <> s.zone_name OR t.service_zone <> s.service_zone)
    THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *
WHEN NOT MATCHED BY SOURCE THEN DELETE;

-- Simulated telematics feed: one driver/vehicle per trip natural key.
MERGE INTO silver_fleet_trip_log t
USING (
    SELECT vendor_id, pickup_ts, pickup_location_id, driver_id, vehicle_id
    FROM (
        SELECT TRY_CAST(vendor_id AS INT)                AS vendor_id,
               TRY_CAST(pickup_datetime AS TIMESTAMP)    AS pickup_ts,
               TRY_CAST(pickup_location_id AS INT)       AS pickup_location_id,
               UPPER(TRIM(driver_id))                    AS driver_id,
               UPPER(TRIM(vehicle_id))                   AS vehicle_id,
               ROW_NUMBER() OVER (PARTITION BY vendor_id, pickup_datetime, pickup_location_id
                                  ORDER BY _ingested_at DESC) AS rn
        FROM bronze_fleet_trip_log
        WHERE _ingested_at > CAST('${watermark_ts}' AS TIMESTAMP)
    ) f
    WHERE rn = 1 AND pickup_ts IS NOT NULL
) s
ON t.vendor_id = s.vendor_id AND t.pickup_ts = s.pickup_ts AND t.pickup_location_id = s.pickup_location_id
WHEN MATCHED AND (t.driver_id <> s.driver_id OR t.vehicle_id <> s.vehicle_id) THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *;

MERGE INTO silver_fleet_shift t
USING (
    SELECT vehicle_id, shift_date, shift_start, shift_end,
           CAST((unix_timestamp(shift_end) - unix_timestamp(shift_start)) / 60.0 AS DECIMAL(9,2)) AS shift_minutes
    FROM (
        SELECT UPPER(TRIM(vehicle_id))             AS vehicle_id,
               TRY_CAST(shift_date AS DATE)        AS shift_date,
               TRY_CAST(shift_start AS TIMESTAMP)  AS shift_start,
               TRY_CAST(shift_end AS TIMESTAMP)    AS shift_end,
               ROW_NUMBER() OVER (PARTITION BY vehicle_id, shift_date ORDER BY _ingested_at DESC) AS rn
        FROM bronze_fleet_shift
        WHERE _ingested_at > CAST('${watermark_ts}' AS TIMESTAMP)
    ) x
    WHERE rn = 1 AND shift_end > shift_start
) s
ON t.vehicle_id = s.vehicle_id AND t.shift_date = s.shift_date
WHEN MATCHED AND (t.shift_start <> s.shift_start OR t.shift_end <> s.shift_end) THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *;
