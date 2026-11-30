/* =============================================================================
   01_schemas_tables.sql
   Warehouse: wh_transport (Fabric Warehouse, T-SQL)
   Serving layer between the gold lakehouse and the semantic model:
     etl  - control tables and load procedures
     dw   - star schema (loaded incrementally from lh_transport gold tables)
     rpt  - KPI views: the stable contract for SQL consumers and the model
   Fabric Warehouse notes: VARCHAR only (no NVARCHAR), DATETIME2(6),
   PRIMARY KEY must be NONCLUSTERED NOT ENFORCED (metadata for the optimizer).
   STATUS: reference T-SQL, not executed (no Fabric workspace in this repo).
   The equivalent logic runs in DuckDB via tests/validate.py.
   ============================================================================= */

IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'etl') EXEC('CREATE SCHEMA etl');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'dw')  EXEC('CREATE SCHEMA dw');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'rpt') EXEC('CREATE SCHEMA rpt');
GO

IF OBJECT_ID('etl.load_watermark') IS NULL
CREATE TABLE etl.load_watermark (
    table_name     VARCHAR(128) NOT NULL,
    watermark_ts   DATETIME2(6) NOT NULL,
    updated_at     DATETIME2(6) NOT NULL,
    pipeline_run_id VARCHAR(64) NULL
);
GO

IF OBJECT_ID('etl.load_log') IS NULL
CREATE TABLE etl.load_log (
    pipeline_run_id VARCHAR(64)  NOT NULL,
    table_name      VARCHAR(128) NOT NULL,
    rows_deleted    BIGINT       NULL,
    rows_inserted   BIGINT       NULL,
    status          VARCHAR(20)  NOT NULL,
    message         VARCHAR(4000) NULL,
    logged_at       DATETIME2(6) NOT NULL
);
GO

IF OBJECT_ID('dw.fact_trip') IS NULL
CREATE TABLE dw.fact_trip (
    trip_id                 CHAR(64)      NOT NULL,
    pickup_date_key         INT           NOT NULL,
    pickup_hour             SMALLINT      NOT NULL,
    pickup_ts               DATETIME2(6)  NOT NULL,
    dropoff_ts              DATETIME2(6)  NOT NULL,
    vendor_key              INT           NOT NULL,
    pickup_location_key     INT           NOT NULL,
    dropoff_location_key    INT           NOT NULL,
    payment_type_key        INT           NOT NULL,
    rate_code_key           INT           NOT NULL,
    driver_key              BIGINT        NOT NULL,
    vehicle_key             BIGINT        NOT NULL,
    passenger_count         SMALLINT      NULL,
    trip_distance_mi        DECIMAL(9,2)  NOT NULL,
    trip_duration_min       DECIMAL(9,2)  NOT NULL,
    fare_amount             DECIMAL(12,2) NOT NULL,
    extra_amount            DECIMAL(12,2) NULL,
    tip_amount              DECIMAL(12,2) NULL,
    tolls_amount            DECIMAL(12,2) NULL,
    taxes_surcharges_amount DECIMAL(12,2) NULL,
    gross_amount            DECIMAL(12,2) NOT NULL,
    operator_revenue        DECIMAL(12,2) NOT NULL,
    estimated_cost          DECIMAL(12,2) NULL,
    estimated_profit        DECIMAL(12,2) NULL,
    row_hash                CHAR(64)      NOT NULL,
    gold_loaded_at          DATETIME2(6)  NOT NULL
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.key_constraints WHERE name = 'pk_fact_trip')
    ALTER TABLE dw.fact_trip ADD CONSTRAINT pk_fact_trip PRIMARY KEY NONCLUSTERED (trip_id) NOT ENFORCED;
GO

IF OBJECT_ID('dw.fact_vehicle_shift') IS NULL
CREATE TABLE dw.fact_vehicle_shift (
    vehicle_key                BIGINT        NOT NULL,
    shift_date_key             INT           NOT NULL,
    shift_minutes              DECIMAL(9,2)  NOT NULL,
    engaged_minutes            DECIMAL(9,2)  NOT NULL,
    trips_in_shift             INT           NOT NULL,
    operator_revenue_in_shift  DECIMAL(12,2) NOT NULL
);
GO

IF OBJECT_ID('dw.dim_date') IS NULL
CREATE TABLE dw.dim_date (
    date_key INT NOT NULL, calendar_date DATE NOT NULL, calendar_year SMALLINT NOT NULL,
    calendar_quarter SMALLINT NOT NULL, month_number SMALLINT NOT NULL, month_name VARCHAR(12) NOT NULL,
    year_month CHAR(7) NOT NULL, day_of_month SMALLINT NOT NULL, day_name VARCHAR(12) NOT NULL,
    day_of_week_iso SMALLINT NOT NULL, is_weekend BIT NOT NULL, iso_week SMALLINT NOT NULL
);
IF OBJECT_ID('dw.dim_hour') IS NULL
CREATE TABLE dw.dim_hour (hour_key SMALLINT NOT NULL, hour_of_day SMALLINT NOT NULL, day_part VARCHAR(20) NOT NULL);
IF OBJECT_ID('dw.dim_zone') IS NULL
CREATE TABLE dw.dim_zone (location_key INT NOT NULL, location_id INT NOT NULL, borough VARCHAR(40) NOT NULL,
                          zone_name VARCHAR(100) NOT NULL, service_zone VARCHAR(40) NOT NULL);
IF OBJECT_ID('dw.dim_driver') IS NULL
CREATE TABLE dw.dim_driver (driver_key BIGINT NOT NULL, driver_id VARCHAR(40) NOT NULL, first_seen_date DATE NULL);
IF OBJECT_ID('dw.dim_vehicle') IS NULL
CREATE TABLE dw.dim_vehicle (vehicle_key BIGINT NOT NULL, vehicle_id VARCHAR(40) NOT NULL, first_seen_date DATE NULL);
IF OBJECT_ID('dw.dim_vendor') IS NULL
CREATE TABLE dw.dim_vendor (vendor_key INT NOT NULL, vendor_name VARCHAR(60) NOT NULL);
IF OBJECT_ID('dw.dim_payment_type') IS NULL
CREATE TABLE dw.dim_payment_type (payment_type_key INT NOT NULL, payment_type_name VARCHAR(40) NOT NULL, is_card BIT NOT NULL);
IF OBJECT_ID('dw.dim_rate_code') IS NULL
CREATE TABLE dw.dim_rate_code (rate_code_key INT NOT NULL, rate_code_name VARCHAR(40) NOT NULL);
GO

-- Row-level security mapping: which vendor(s) a user may see (see 04_security_rls.sql)
IF OBJECT_ID('dw.security_user_vendor') IS NULL
CREATE TABLE dw.security_user_vendor (user_principal_name VARCHAR(256) NOT NULL, vendor_key INT NOT NULL);
GO
