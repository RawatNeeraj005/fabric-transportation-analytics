-- =============================================================================
-- 20_gold_dimensions.sql
-- Conformed dimensions for the star schema.
--   gold_dim_date / gold_dim_hour : deterministic, rebuilt each run
--   gold_dim_zone                 : Type 1 from silver_zone (key = LocationID)
--   gold_dim_driver / _vehicle    : stable surrogate keys - new members get
--                                   MAX(key) + ROW_NUMBER(); existing keys are
--                                   never renumbered, so a reload cannot break
--                                   fact foreign keys or report bookmarks.
-- =============================================================================

CREATE OR REPLACE TABLE gold_dim_date USING DELTA AS
SELECT
    CAST(date_format(d, 'yyyyMMdd') AS INT)              AS date_key,
    d                                                    AS calendar_date,
    year(d)                                              AS calendar_year,
    quarter(d)                                           AS calendar_quarter,
    month(d)                                             AS month_number,
    date_format(d, 'MMMM')                               AS month_name,
    date_format(d, 'yyyy-MM')                            AS year_month,
    dayofmonth(d)                                        AS day_of_month,
    date_format(d, 'EEEE')                               AS day_name,
    CASE date_format(d, 'E') WHEN 'Mon' THEN 1 WHEN 'Tue' THEN 2 WHEN 'Wed' THEN 3 WHEN 'Thu' THEN 4
                             WHEN 'Fri' THEN 5 WHEN 'Sat' THEN 6 ELSE 7 END AS day_of_week_iso,
    CASE WHEN date_format(d, 'E') IN ('Sat', 'Sun') THEN true ELSE false END AS is_weekend,
    weekofyear(d)                                        AS iso_week
FROM (
    SELECT CAST(explode(sequence(DATE '2023-01-01', DATE '2026-12-31', INTERVAL 1 DAY)) AS DATE) AS d
) x;

CREATE OR REPLACE TABLE gold_dim_hour USING DELTA AS
SELECT
    h AS hour_key,
    h AS hour_of_day,
    CASE WHEN h BETWEEN 7 AND 9   THEN 'AM peak'
         WHEN h BETWEEN 10 AND 15 THEN 'Midday'
         WHEN h BETWEEN 16 AND 19 THEN 'PM peak'
         WHEN h BETWEEN 20 AND 23 THEN 'Evening'
         ELSE 'Overnight' END     AS day_part
FROM (SELECT explode(sequence(0, 23, 1)) AS h) x;

MERGE INTO gold_dim_zone t
USING (
    SELECT location_id AS location_key, location_id, borough, zone_name, service_zone
    FROM silver_zone
) s
ON t.location_key = s.location_key
WHEN MATCHED AND (t.borough <> s.borough OR t.zone_name <> s.zone_name OR t.service_zone <> s.service_zone)
    THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *;

MERGE INTO gold_dim_driver t
USING (
    SELECT n.driver_id,
           n.first_seen_date,
           COALESCE(m.max_key, 0) + ROW_NUMBER() OVER (ORDER BY n.driver_id) AS driver_key
    FROM (
        SELECT driver_id, MIN(CAST(pickup_ts AS DATE)) AS first_seen_date
        FROM silver_fleet_trip_log
        GROUP BY driver_id
    ) n
    CROSS JOIN (SELECT MAX(driver_key) AS max_key FROM gold_dim_driver WHERE driver_key > 0) m
    WHERE NOT EXISTS (SELECT 1 FROM gold_dim_driver d WHERE d.driver_id = n.driver_id)
) s
ON t.driver_id = s.driver_id
WHEN NOT MATCHED THEN
    INSERT (driver_key, driver_id, first_seen_date, _updated_at)
    VALUES (s.driver_key, s.driver_id, s.first_seen_date, current_timestamp);

MERGE INTO gold_dim_vehicle t
USING (
    SELECT n.vehicle_id,
           n.first_seen_date,
           COALESCE(m.max_key, 0) + ROW_NUMBER() OVER (ORDER BY n.vehicle_id) AS vehicle_key
    FROM (
        SELECT vehicle_id, MIN(first_date) AS first_seen_date
        FROM (
            SELECT vehicle_id, CAST(pickup_ts AS DATE) AS first_date FROM silver_fleet_trip_log
            UNION ALL
            SELECT vehicle_id, shift_date FROM silver_fleet_shift
        ) u
        GROUP BY vehicle_id
    ) n
    CROSS JOIN (SELECT MAX(vehicle_key) AS max_key FROM gold_dim_vehicle WHERE vehicle_key > 0) m
    WHERE NOT EXISTS (SELECT 1 FROM gold_dim_vehicle v WHERE v.vehicle_id = n.vehicle_id)
) s
ON t.vehicle_id = s.vehicle_id
WHEN NOT MATCHED THEN
    INSERT (vehicle_key, vehicle_id, first_seen_date, _updated_at)
    VALUES (s.vehicle_key, s.vehicle_id, s.first_seen_date, current_timestamp);
