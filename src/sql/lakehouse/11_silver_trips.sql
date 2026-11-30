-- =============================================================================
-- 11_silver_trips.sql
-- Bronze -> Silver for trip records.
--   1. Type every column with TRY_CAST (bad values become NULL, never fail the job)
--   2. Build trip_id (natural-key hash) and row_hash (content hash)
--   3. De-duplicate: latest ingested record per trip_id wins
--   4. Apply DQ rules (src/dq/dq_rules.yaml); failing rows go to quarantine
--   5. MERGE valid rows (insert new, update only when row_hash changed)
-- Parameter: ${watermark_ts} = last successful bronze _ingested_at processed.
-- =============================================================================

CREATE OR REPLACE TEMP VIEW vw_trips_typed AS
SELECT
    sha2(concat_ws('|', TRIM(VendorID), TRIM(tpep_pickup_datetime), TRIM(tpep_dropoff_datetime),
                        TRIM(PULocationID), TRIM(DOLocationID)), 256)               AS trip_id,
    sha2(concat_ws('|', VendorID, tpep_pickup_datetime, tpep_dropoff_datetime, passenger_count,
                        trip_distance, RatecodeID, store_and_fwd_flag, PULocationID, DOLocationID,
                        payment_type, fare_amount, extra, mta_tax, tip_amount, tolls_amount,
                        improvement_surcharge, total_amount, congestion_surcharge), 256) AS row_hash,
    concat_ws('|', VendorID, tpep_pickup_datetime, tpep_dropoff_datetime, passenger_count,
                   trip_distance, RatecodeID, store_and_fwd_flag, PULocationID, DOLocationID,
                   payment_type, fare_amount, extra, mta_tax, tip_amount, tolls_amount,
                   improvement_surcharge, total_amount, congestion_surcharge)        AS raw_payload,
    TRY_CAST(VendorID AS INT)                         AS vendor_id,
    TRY_CAST(tpep_pickup_datetime AS TIMESTAMP)       AS pickup_ts,
    TRY_CAST(tpep_dropoff_datetime AS TIMESTAMP)      AS dropoff_ts,
    TRY_CAST(passenger_count AS INT)                  AS passenger_count,
    TRY_CAST(trip_distance AS DECIMAL(9,2))           AS trip_distance_mi,
    TRY_CAST(RatecodeID AS INT)                       AS rate_code_id,
    UPPER(TRIM(store_and_fwd_flag))                   AS store_and_fwd_flag,
    TRY_CAST(PULocationID AS INT)                     AS pickup_location_id,
    TRY_CAST(DOLocationID AS INT)                     AS dropoff_location_id,
    TRY_CAST(payment_type AS INT)                     AS payment_type_id,
    TRY_CAST(fare_amount AS DECIMAL(12,2))            AS fare_amount,
    TRY_CAST(extra AS DECIMAL(12,2))                  AS extra_amount,
    TRY_CAST(mta_tax AS DECIMAL(12,2))                AS mta_tax_amount,
    TRY_CAST(tip_amount AS DECIMAL(12,2))             AS tip_amount,
    TRY_CAST(tolls_amount AS DECIMAL(12,2))           AS tolls_amount,
    TRY_CAST(improvement_surcharge AS DECIMAL(12,2))  AS improvement_surcharge,
    TRY_CAST(congestion_surcharge AS DECIMAL(12,2))   AS congestion_surcharge,
    TRY_CAST(total_amount AS DECIMAL(12,2))           AS total_amount,
    _source_file,
    _batch_id,
    _ingested_at
FROM bronze_trips
WHERE _ingested_at > CAST('${watermark_ts}' AS TIMESTAMP);

-- Exact re-deliveries and corrected re-sends collapse to the latest version.
CREATE OR REPLACE TEMP VIEW vw_trips_dedup AS
SELECT *
FROM (
    SELECT t.*,
           ROW_NUMBER() OVER (PARTITION BY trip_id ORDER BY _ingested_at DESC, _source_file DESC, row_hash) AS rn
    FROM vw_trips_typed t
) d
WHERE rn = 1;

CREATE OR REPLACE TEMP VIEW vw_trips_validated AS
SELECT
    d.*,
    CAST((unix_timestamp(d.dropoff_ts) - unix_timestamp(d.pickup_ts)) / 60.0 AS DECIMAL(9,2)) AS trip_duration_min,
    NULLIF(concat_ws(';',
        CASE WHEN d.pickup_ts IS NULL OR d.dropoff_ts IS NULL OR d.vendor_id IS NULL
                  OR d.fare_amount IS NULL OR d.total_amount IS NULL
                  OR d.pickup_location_id IS NULL OR d.dropoff_location_id IS NULL     THEN 'PARSE_ERROR' END,
        CASE WHEN d.fare_amount < 0 OR d.total_amount < 0                              THEN 'NEG_AMOUNT' END,
        CASE WHEN d.dropoff_ts <= d.pickup_ts
                  OR (unix_timestamp(d.dropoff_ts) - unix_timestamp(d.pickup_ts)) > 6 * 3600 THEN 'BAD_DURATION' END,
        CASE WHEN d.trip_distance_mi < 0 OR d.trip_distance_mi > 200                   THEN 'BAD_DISTANCE' END,
        CASE WHEN d.passenger_count > 9                                                 THEN 'BAD_PASSENGERS' END,
        CASE WHEN (d.pickup_location_id IS NOT NULL AND pz.location_id IS NULL)
               OR (d.dropoff_location_id IS NOT NULL AND dz.location_id IS NULL)       THEN 'UNKNOWN_ZONE' END,
        CASE WHEN d.fare_amount >= 0 AND d.total_amount >= 0
              AND ABS(d.total_amount - (COALESCE(d.fare_amount,0) + COALESCE(d.extra_amount,0) + COALESCE(d.mta_tax_amount,0)
                     + COALESCE(d.tip_amount,0) + COALESCE(d.tolls_amount,0) + COALESCE(d.improvement_surcharge,0)
                     + COALESCE(d.congestion_surcharge,0))) > 0.05                      THEN 'TOTAL_MISMATCH' END
    ), '') AS dq_reasons
FROM vw_trips_dedup d
LEFT JOIN silver_zone pz ON pz.location_id = d.pickup_location_id
LEFT JOIN silver_zone dz ON dz.location_id = d.dropoff_location_id;

MERGE INTO silver_trips t
USING (
    SELECT trip_id, vendor_id, pickup_ts, dropoff_ts, CAST(pickup_ts AS DATE) AS pickup_date,
           passenger_count, trip_distance_mi, trip_duration_min, rate_code_id, store_and_fwd_flag,
           pickup_location_id, dropoff_location_id, payment_type_id, fare_amount, extra_amount,
           mta_tax_amount, tip_amount, tolls_amount, improvement_surcharge, congestion_surcharge,
           total_amount, row_hash, _source_file, _batch_id, current_timestamp AS _silver_loaded_at
    FROM vw_trips_validated
    WHERE dq_reasons IS NULL
) s
ON t.trip_id = s.trip_id
WHEN MATCHED AND t.row_hash <> s.row_hash THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *;

-- Quarantine is append-only but idempotent for a re-run of the same batch.
MERGE INTO silver_trips_quarantine t
USING (
    SELECT trip_id, row_hash, dq_reasons, raw_payload, _source_file, _batch_id,
           current_timestamp AS _quarantined_at
    FROM vw_trips_validated
    WHERE dq_reasons IS NOT NULL
) s
ON t.row_hash = s.row_hash AND t._batch_id = s._batch_id
WHEN NOT MATCHED THEN INSERT *;
