-- =============================================================================
-- 22_gold_aggregates.sql
-- Pre-aggregated gold tables that feed the Warehouse KPI views and the
-- semantic model (Direct Lake). Rebuilt from gold_fact_trip each run; at full
-- NYC volume switch to a replaceWhere on the affected pickup_date_key range.
-- =============================================================================

-- Vehicle-day utilization fact (grain: vehicle x shift_date).
-- engaged minutes = trip minutes inside the shift window (clipped at shift end).
CREATE OR REPLACE TABLE gold_fact_vehicle_shift USING DELTA AS
SELECT
    COALESCE(vk.vehicle_key, CAST(-1 AS BIGINT))                                 AS vehicle_key,
    CAST(date_format(sh.shift_date, 'yyyyMMdd') AS INT)                         AS shift_date_key,
    sh.shift_minutes,
    CAST(COALESCE(SUM(
        CASE WHEN f.trip_id IS NULL THEN 0
             ELSE (unix_timestamp(LEAST(f.dropoff_ts, sh.shift_end)) - unix_timestamp(f.pickup_ts)) / 60.0
        END), 0) AS DECIMAL(9,2))                                               AS engaged_minutes,
    COUNT(f.trip_id)                                                            AS trips_in_shift,
    CAST(COALESCE(SUM(f.operator_revenue), 0) AS DECIMAL(12,2))                 AS operator_revenue_in_shift
FROM silver_fleet_shift sh
LEFT JOIN gold_dim_vehicle vk ON vk.vehicle_id = sh.vehicle_id
LEFT JOIN gold_fact_trip   f  ON f.vehicle_key = vk.vehicle_key
                             AND f.pickup_ts >= sh.shift_start
                             AND f.pickup_ts <  sh.shift_end
GROUP BY COALESCE(vk.vehicle_key, CAST(-1 AS BIGINT)), sh.shift_date, sh.shift_minutes;

-- Hourly demand (grain: date x hour). Zero-trip hours are NOT materialised;
-- the semantic model fills them via the date x hour dimensions.
CREATE OR REPLACE TABLE gold_agg_hourly_demand USING DELTA AS
SELECT
    pickup_date_key,
    pickup_hour,
    COUNT(*)                                          AS trip_count,
    CAST(SUM(operator_revenue) AS DECIMAL(14,2))      AS operator_revenue,
    CAST(SUM(gross_amount) AS DECIMAL(14,2))          AS gross_amount,
    CAST(SUM(trip_distance_mi) AS DECIMAL(14,2))      AS trip_distance_mi,
    CAST(AVG(trip_duration_min) AS DECIMAL(9,2))      AS avg_trip_duration_min
FROM gold_fact_trip
GROUP BY pickup_date_key, pickup_hour;

-- Driver-day performance (grain: driver x date). Unknown driver (-1) kept so
-- totals reconcile to the trip fact.
CREATE OR REPLACE TABLE gold_agg_driver_daily USING DELTA AS
SELECT
    driver_key,
    pickup_date_key,
    COUNT(*)                                          AS trip_count,
    CAST(SUM(operator_revenue) AS DECIMAL(14,2))      AS operator_revenue,
    CAST(SUM(tip_amount) AS DECIMAL(14,2))            AS tip_amount,
    CAST(SUM(fare_amount) AS DECIMAL(14,2))           AS fare_amount,
    CAST(SUM(trip_distance_mi) AS DECIMAL(14,2))      AS trip_distance_mi,
    CAST(SUM(trip_duration_min) AS DECIMAL(14,2))     AS engaged_minutes,
    CAST(SUM(estimated_profit) AS DECIMAL(14,2))      AS estimated_profit
FROM gold_fact_trip
GROUP BY driver_key, pickup_date_key;
