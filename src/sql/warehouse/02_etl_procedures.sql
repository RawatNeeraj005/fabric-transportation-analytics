/* =============================================================================
   02_etl_procedures.sql
   Incremental, idempotent load of dw.* from the gold lakehouse (cross-database
   query on the lakehouse SQL analytics endpoint: lh_transport.dbo.<table>).
   Pattern per fact: changed keys since watermark -> DELETE those keys ->
   INSERT current version, inside one transaction. Re-running with the same
   watermark rewrites the same rows (idempotent). Fabric Warehouse also supports
   MERGE; DELETE+INSERT is kept because it is simpler to reason about and
   benchmarked well for append-heavy facts.
   STATUS: reference T-SQL, not executed. Logic mirrors 21_gold_fact_trip.sql,
   which tests/validate.py runs.
   ============================================================================= */

CREATE OR ALTER PROCEDURE etl.usp_load_dimensions
    @pipeline_run_id VARCHAR(64)
AS
BEGIN
    SET NOCOUNT ON;
    -- Small dimensions: full refresh in one transaction (cheap, always consistent)
    BEGIN TRANSACTION;
        DELETE FROM dw.dim_zone;
        INSERT INTO dw.dim_zone SELECT location_key, location_id, borough, zone_name, service_zone
        FROM lh_transport.dbo.gold_dim_zone;

        DELETE FROM dw.dim_driver;
        INSERT INTO dw.dim_driver SELECT driver_key, driver_id, first_seen_date FROM lh_transport.dbo.gold_dim_driver;

        DELETE FROM dw.dim_vehicle;
        INSERT INTO dw.dim_vehicle SELECT vehicle_key, vehicle_id, first_seen_date FROM lh_transport.dbo.gold_dim_vehicle;

        DELETE FROM dw.dim_vendor;
        INSERT INTO dw.dim_vendor SELECT vendor_key, vendor_name FROM lh_transport.dbo.gold_dim_vendor;

        DELETE FROM dw.dim_payment_type;
        INSERT INTO dw.dim_payment_type SELECT payment_type_key, payment_type_name, is_card
        FROM lh_transport.dbo.gold_dim_payment_type;

        DELETE FROM dw.dim_rate_code;
        INSERT INTO dw.dim_rate_code SELECT rate_code_key, rate_code_name FROM lh_transport.dbo.gold_dim_rate_code;

        DELETE FROM dw.dim_hour;
        INSERT INTO dw.dim_hour SELECT hour_key, hour_of_day, day_part FROM lh_transport.dbo.gold_dim_hour;

        IF NOT EXISTS (SELECT 1 FROM dw.dim_date)
            INSERT INTO dw.dim_date SELECT * FROM lh_transport.dbo.gold_dim_date;
    COMMIT TRANSACTION;

    INSERT INTO etl.load_log VALUES (@pipeline_run_id, 'dw.dim_*', NULL, NULL, 'OK', NULL, SYSUTCDATETIME());
END;
GO

CREATE OR ALTER PROCEDURE etl.usp_load_fact_trip
    @pipeline_run_id VARCHAR(64)
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @wm DATETIME2(6) = COALESCE(
        (SELECT MAX(watermark_ts) FROM etl.load_watermark WHERE table_name = 'dw.fact_trip'),
        '1900-01-01');
    DECLARE @new_wm DATETIME2(6), @deleted BIGINT, @inserted BIGINT;

    -- Stage the changed rows once (gold MERGE stamps _gold_loaded_at on insert/update only)
    DROP TABLE IF EXISTS etl.stg_fact_trip;
    CREATE TABLE etl.stg_fact_trip AS
    SELECT * FROM lh_transport.dbo.gold_fact_trip WHERE _gold_loaded_at > @wm;

    SELECT @new_wm = MAX(_gold_loaded_at) FROM etl.stg_fact_trip;
    IF @new_wm IS NULL
    BEGIN
        INSERT INTO etl.load_log VALUES (@pipeline_run_id, 'dw.fact_trip', 0, 0, 'NOOP', 'no new gold rows', SYSUTCDATETIME());
        RETURN;
    END;

    BEGIN TRY
        BEGIN TRANSACTION;
            DELETE f FROM dw.fact_trip AS f
            WHERE EXISTS (SELECT 1 FROM etl.stg_fact_trip s WHERE s.trip_id = f.trip_id);
            SET @deleted = @@ROWCOUNT;

            INSERT INTO dw.fact_trip
            SELECT trip_id, pickup_date_key, pickup_hour, pickup_ts, dropoff_ts, vendor_key,
                   pickup_location_key, dropoff_location_key, payment_type_key, rate_code_key,
                   driver_key, vehicle_key, passenger_count, trip_distance_mi, trip_duration_min,
                   fare_amount, extra_amount, tip_amount, tolls_amount, taxes_surcharges_amount,
                   gross_amount, operator_revenue, estimated_cost, estimated_profit, row_hash, _gold_loaded_at
            FROM etl.stg_fact_trip;
            SET @inserted = @@ROWCOUNT;

            DELETE FROM etl.load_watermark WHERE table_name = 'dw.fact_trip';
            INSERT INTO etl.load_watermark VALUES ('dw.fact_trip', @new_wm, SYSUTCDATETIME(), @pipeline_run_id);
        COMMIT TRANSACTION;
        INSERT INTO etl.load_log VALUES (@pipeline_run_id, 'dw.fact_trip', @deleted, @inserted, 'OK', NULL, SYSUTCDATETIME());
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        INSERT INTO etl.load_log VALUES (@pipeline_run_id, 'dw.fact_trip', NULL, NULL, 'FAILED', ERROR_MESSAGE(), SYSUTCDATETIME());
        THROW;
    END CATCH;
END;
GO

CREATE OR ALTER PROCEDURE etl.usp_load_fact_vehicle_shift
    @pipeline_run_id VARCHAR(64)
AS
BEGIN
    SET NOCOUNT ON;
    -- Rebuilt from gold each run (small: vehicles x days). Atomic swap via transaction.
    BEGIN TRANSACTION;
        DELETE FROM dw.fact_vehicle_shift;
        INSERT INTO dw.fact_vehicle_shift
        SELECT vehicle_key, shift_date_key, shift_minutes, engaged_minutes, trips_in_shift, operator_revenue_in_shift
        FROM lh_transport.dbo.gold_fact_vehicle_shift;
    COMMIT TRANSACTION;
    INSERT INTO etl.load_log VALUES (@pipeline_run_id, 'dw.fact_vehicle_shift', NULL, @@ROWCOUNT, 'OK', NULL, SYSUTCDATETIME());
END;
GO

CREATE OR ALTER PROCEDURE etl.usp_load_all
    @pipeline_run_id VARCHAR(64)
AS
BEGIN
    EXEC etl.usp_load_dimensions        @pipeline_run_id;
    EXEC etl.usp_load_fact_trip         @pipeline_run_id;
    EXEC etl.usp_load_fact_vehicle_shift @pipeline_run_id;
END;
GO
