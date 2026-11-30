-- =============================================================================
-- 21_gold_fact_trip.sql
-- Silver -> Gold fact at grain: ONE ROW PER VALID TRIP.
-- Incremental scope = silver rows loaded after ${watermark_ts}
--                   + fact rows still on the Unknown driver (late-arriving
--                     telematics are re-resolved on every run).
-- Revenue definitions (see README > KPIs):
--   gross_amount            = total_amount as collected from the rider
--   taxes_surcharges_amount = mta_tax + improvement + congestion (pass-through)
--   operator_revenue        = fare + extra + tip   (tolls and pass-throughs excluded)
--   estimated_cost          = miles * cost_per_mile + minutes * cost_per_engaged_minute
--                             + card fee on card trips        (ASSUMPTION, cfg_cost_assumption)
--   estimated_profit        = operator_revenue - estimated_cost
-- =============================================================================

CREATE OR REPLACE TEMP VIEW vw_fact_trip_source AS
SELECT
    s.trip_id,
    CAST(date_format(s.pickup_date, 'yyyyMMdd') AS INT)              AS pickup_date_key,
    hour(s.pickup_ts)                                                AS pickup_hour,
    s.pickup_ts,
    s.dropoff_ts,
    COALESCE(v.vendor_key, -1)                                       AS vendor_key,
    COALESCE(pz.location_key, -1)                                    AS pickup_location_key,
    COALESCE(dz.location_key, -1)                                    AS dropoff_location_key,
    COALESCE(pt.payment_type_key, -1)                                AS payment_type_key,
    COALESCE(rc.rate_code_key, -1)                                   AS rate_code_key,
    COALESCE(dd.driver_key, CAST(-1 AS BIGINT))                      AS driver_key,
    COALESCE(dv.vehicle_key, CAST(-1 AS BIGINT))                     AS vehicle_key,
    s.passenger_count,
    s.trip_distance_mi,
    s.trip_duration_min,
    s.fare_amount,
    s.extra_amount,
    s.tip_amount,
    s.tolls_amount,
    CAST(COALESCE(s.mta_tax_amount,0) + COALESCE(s.improvement_surcharge,0)
         + COALESCE(s.congestion_surcharge,0) AS DECIMAL(12,2))      AS taxes_surcharges_amount,
    s.total_amount                                                   AS gross_amount,
    CAST(COALESCE(s.fare_amount,0) + COALESCE(s.extra_amount,0)
         + COALESCE(s.tip_amount,0) AS DECIMAL(12,2))                AS operator_revenue,
    CAST(ROUND(s.trip_distance_mi * c.cost_per_mile
             + s.trip_duration_min * c.cost_per_engaged_minute
             + CASE WHEN pt.is_card THEN s.total_amount * c.card_fee_pct ELSE 0 END, 2)
         AS DECIMAL(12,2))                                           AS estimated_cost,
    s.row_hash                                                       AS silver_row_hash
FROM silver_trips s
LEFT JOIN gold_fact_trip         gf ON gf.trip_id = s.trip_id
LEFT JOIN silver_fleet_trip_log  fl ON fl.vendor_id = s.vendor_id
                                   AND fl.pickup_ts = s.pickup_ts
                                   AND fl.pickup_location_id = s.pickup_location_id
LEFT JOIN gold_dim_driver        dd ON dd.driver_id  = fl.driver_id
LEFT JOIN gold_dim_vehicle       dv ON dv.vehicle_id = fl.vehicle_id
LEFT JOIN gold_dim_vendor        v  ON v.vendor_key  = s.vendor_id
LEFT JOIN gold_dim_zone          pz ON pz.location_key = s.pickup_location_id
LEFT JOIN gold_dim_zone          dz ON dz.location_key = s.dropoff_location_id
LEFT JOIN gold_dim_payment_type  pt ON pt.payment_type_key = s.payment_type_id
LEFT JOIN gold_dim_rate_code     rc ON rc.rate_code_key = s.rate_code_id
LEFT JOIN cfg_cost_assumption    c  ON s.pickup_date BETWEEN c.effective_from AND c.effective_to
WHERE s._silver_loaded_at > CAST('${watermark_ts}' AS TIMESTAMP)
   OR gf.driver_key = -1
   OR gf.trip_id IS NULL;

MERGE INTO gold_fact_trip t
USING (
    SELECT trip_id, pickup_date_key, pickup_hour, pickup_ts, dropoff_ts, vendor_key,
           pickup_location_key, dropoff_location_key, payment_type_key, rate_code_key,
           driver_key, vehicle_key, passenger_count, trip_distance_mi, trip_duration_min,
           fare_amount, extra_amount, tip_amount, tolls_amount, taxes_surcharges_amount,
           gross_amount, operator_revenue, estimated_cost,
           CAST(operator_revenue - estimated_cost AS DECIMAL(12,2))  AS estimated_profit,
           sha2(concat_ws('|', silver_row_hash, CAST(driver_key AS STRING), CAST(vehicle_key AS STRING),
                          CAST(estimated_cost AS STRING)), 256)       AS row_hash,
           current_timestamp                                          AS _gold_loaded_at
    FROM vw_fact_trip_source
) s
ON t.trip_id = s.trip_id
WHEN MATCHED AND t.row_hash <> s.row_hash THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *;
