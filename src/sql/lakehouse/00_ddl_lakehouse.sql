-- =============================================================================
-- 00_ddl_lakehouse.sql
-- Lakehouse: lh_transport   Engine: Fabric Spark SQL (Delta)   Idempotent: yes
--
-- Medallion tables. Bronze keeps every source column as STRING so ingestion
-- never fails on a bad value; typing and validation happen in silver.
-- The test harness (tests/validate.py) runs this same file in DuckDB after
-- stripping the Delta-only clauses (USING DELTA / PARTITIONED BY / TBLPROPERTIES).
-- =============================================================================

-- ---------------------------------------------------------------- BRONZE ----
CREATE TABLE IF NOT EXISTS bronze_trips (
    VendorID               STRING,
    tpep_pickup_datetime   STRING,
    tpep_dropoff_datetime  STRING,
    passenger_count        STRING,
    trip_distance          STRING,
    RatecodeID             STRING,
    store_and_fwd_flag     STRING,
    PULocationID           STRING,
    DOLocationID           STRING,
    payment_type           STRING,
    fare_amount            STRING,
    extra                  STRING,
    mta_tax                STRING,
    tip_amount             STRING,
    tolls_amount           STRING,
    improvement_surcharge  STRING,
    total_amount           STRING,
    congestion_surcharge   STRING,
    _source_file           STRING,
    _batch_id              STRING,
    _ingested_at           TIMESTAMP
) USING DELTA
PARTITIONED BY (_batch_id)
TBLPROPERTIES ('delta.appendOnly' = 'true');

CREATE TABLE IF NOT EXISTS bronze_taxi_zone_lookup (
    LocationID    STRING,
    Borough       STRING,
    Zone          STRING,
    service_zone  STRING,
    _source_file  STRING,
    _batch_id     STRING,
    _ingested_at  TIMESTAMP
) USING DELTA;

-- Simulated enrichment feeds (NOT part of the Kaggle dataset; see README)
CREATE TABLE IF NOT EXISTS bronze_fleet_trip_log (
    vendor_id           STRING,
    pickup_datetime     STRING,
    pickup_location_id  STRING,
    driver_id           STRING,
    vehicle_id          STRING,
    _source_file        STRING,
    _batch_id           STRING,
    _ingested_at        TIMESTAMP
) USING DELTA;

CREATE TABLE IF NOT EXISTS bronze_fleet_shift (
    vehicle_id    STRING,
    shift_date    STRING,
    shift_start   STRING,
    shift_end     STRING,
    _source_file  STRING,
    _batch_id     STRING,
    _ingested_at  TIMESTAMP
) USING DELTA;

-- ---------------------------------------------------------------- SILVER ----
CREATE TABLE IF NOT EXISTS silver_trips (
    trip_id                 STRING,          -- sha2 of natural key (vendor, pickup ts, PU, DO, dropoff ts)
    vendor_id               INT,
    pickup_ts               TIMESTAMP,
    dropoff_ts              TIMESTAMP,
    pickup_date             DATE,
    passenger_count         INT,
    trip_distance_mi        DECIMAL(9,2),
    trip_duration_min       DECIMAL(9,2),
    rate_code_id            INT,
    store_and_fwd_flag      STRING,
    pickup_location_id      INT,
    dropoff_location_id     INT,
    payment_type_id         INT,
    fare_amount             DECIMAL(12,2),
    extra_amount            DECIMAL(12,2),
    mta_tax_amount          DECIMAL(12,2),
    tip_amount              DECIMAL(12,2),
    tolls_amount            DECIMAL(12,2),
    improvement_surcharge   DECIMAL(12,2),
    congestion_surcharge    DECIMAL(12,2),
    total_amount            DECIMAL(12,2),
    row_hash                STRING,          -- sha2 of all business columns, drives MERGE updates
    _source_file            STRING,
    _batch_id               STRING,
    _silver_loaded_at       TIMESTAMP
) USING DELTA;
-- Silver is merged by trip_id; OPTIMIZE ZORDER BY (pickup_date, trip_id) weekly.

CREATE TABLE IF NOT EXISTS silver_trips_quarantine (
    trip_id        STRING,
    row_hash       STRING,
    dq_reasons     STRING,                   -- ';'-separated rule codes, see src/dq/dq_rules.yaml
    raw_payload    STRING,                   -- original bronze values, '|' separated
    _source_file   STRING,
    _batch_id      STRING,
    _quarantined_at TIMESTAMP
) USING DELTA;

CREATE TABLE IF NOT EXISTS silver_zone (
    location_id   INT,
    borough       STRING,
    zone_name     STRING,
    service_zone  STRING
) USING DELTA;

CREATE TABLE IF NOT EXISTS silver_fleet_trip_log (
    vendor_id           INT,
    pickup_ts           TIMESTAMP,
    pickup_location_id  INT,
    driver_id           STRING,
    vehicle_id          STRING
) USING DELTA;

CREATE TABLE IF NOT EXISTS silver_fleet_shift (
    vehicle_id    STRING,
    shift_date    DATE,
    shift_start   TIMESTAMP,
    shift_end     TIMESTAMP,
    shift_minutes DECIMAL(9,2)
) USING DELTA;

-- ------------------------------------------------------------------ GOLD ----
CREATE TABLE IF NOT EXISTS gold_dim_zone (
    location_key  INT,                       -- = TLC LocationID; -1 = Unknown member
    location_id   INT,
    borough       STRING,
    zone_name     STRING,
    service_zone  STRING
) USING DELTA;

CREATE TABLE IF NOT EXISTS gold_dim_driver (
    driver_key    BIGINT,                    -- stable surrogate: assigned once, never renumbered
    driver_id     STRING,
    first_seen_date DATE,
    _updated_at   TIMESTAMP
) USING DELTA;

CREATE TABLE IF NOT EXISTS gold_dim_vehicle (
    vehicle_key   BIGINT,
    vehicle_id    STRING,
    first_seen_date DATE,
    _updated_at   TIMESTAMP
) USING DELTA;

CREATE TABLE IF NOT EXISTS gold_fact_trip (
    trip_id                STRING,
    pickup_date_key        INT,
    pickup_hour            INT,
    pickup_ts              TIMESTAMP,
    dropoff_ts             TIMESTAMP,
    vendor_key             INT,
    pickup_location_key    INT,
    dropoff_location_key   INT,
    payment_type_key       INT,
    rate_code_key          INT,
    driver_key             BIGINT,
    vehicle_key            BIGINT,
    passenger_count        INT,
    trip_distance_mi       DECIMAL(9,2),
    trip_duration_min      DECIMAL(9,2),
    fare_amount            DECIMAL(12,2),
    extra_amount           DECIMAL(12,2),
    tip_amount             DECIMAL(12,2),
    tolls_amount           DECIMAL(12,2),
    taxes_surcharges_amount DECIMAL(12,2),
    gross_amount           DECIMAL(12,2),    -- = total_amount as collected
    operator_revenue       DECIMAL(12,2),    -- fare + extra + tip (pass-throughs excluded)
    estimated_cost         DECIMAL(12,2),    -- ASSUMPTION driven, see gold_cost_assumption
    estimated_profit       DECIMAL(12,2),
    row_hash               STRING,
    _gold_loaded_at        TIMESTAMP
) USING DELTA;
-- Not partitioned on purpose: ~3M trips/month at full NYC volume gives tiny daily
-- partitions. Rely on V-Order + OPTIMIZE ZORDER BY (pickup_date_key) instead;
-- revisit (monthly partition column) above ~1B rows.
