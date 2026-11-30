-- =============================================================================
-- tests/sql/kpi_views_duckdb.sql
-- DuckDB equivalent of src/sql/warehouse/03_rpt_kpi_views.sql.
-- Same logic, gold_* lakehouse table names instead of dw.* and DuckDB syntax
-- (CREATE OR REPLACE VIEW instead of CREATE OR ALTER VIEW). Executed by
-- tests/validate.py against the synthetic sample.
-- =============================================================================

CREATE OR REPLACE VIEW rpt_vw_kpi_daily AS
SELECT
    d.calendar_date,
    d.day_name,
    COUNT(f.trip_id)                                                     AS trip_count,
    SUM(f.gross_amount)                                                  AS gross_amount,
    SUM(f.operator_revenue)                                              AS operator_revenue,
    SUM(f.estimated_cost)                                                AS estimated_cost,
    SUM(f.estimated_profit)                                              AS estimated_profit,
    CAST(SUM(f.operator_revenue) / NULLIF(COUNT(f.trip_id), 0) AS DECIMAL(12,2))          AS revenue_per_trip,
    CAST(SUM(f.estimated_profit) / NULLIF(SUM(f.operator_revenue), 0) AS DECIMAL(9,4))    AS est_profit_margin,
    CAST(SUM(f.tip_amount) / NULLIF(SUM(CASE WHEN pt.is_card THEN f.fare_amount END), 0) AS DECIMAL(9,4)) AS card_tip_rate,
    CAST(AVG(f.trip_distance_mi) AS DECIMAL(9,2))                        AS avg_trip_distance_mi,
    CAST(AVG(f.trip_duration_min) AS DECIMAL(9,2))                       AS avg_trip_duration_min
FROM gold_fact_trip f
JOIN gold_dim_date d          ON d.date_key = f.pickup_date_key
JOIN gold_dim_payment_type pt ON pt.payment_type_key = f.payment_type_key
GROUP BY d.calendar_date, d.day_name;

CREATE OR REPLACE VIEW rpt_vw_driver_performance AS
SELECT
    d.year_month,
    dr.driver_id,
    SUM(a.trip_count)                                                    AS trip_count,
    SUM(a.operator_revenue)                                              AS operator_revenue,
    SUM(a.estimated_profit)                                              AS estimated_profit,
    CAST(SUM(a.operator_revenue) / NULLIF(SUM(a.engaged_minutes) / 60.0, 0) AS DECIMAL(12,2)) AS revenue_per_engaged_hour,
    CAST(SUM(a.operator_revenue) / NULLIF(SUM(a.trip_distance_mi), 0) AS DECIMAL(12,2))       AS revenue_per_mile,
    CAST(SUM(a.tip_amount) / NULLIF(SUM(a.fare_amount), 0) AS DECIMAL(9,4))                    AS tip_rate,
    RANK() OVER (PARTITION BY d.year_month
                 ORDER BY SUM(a.operator_revenue) / NULLIF(SUM(a.engaged_minutes), 0) DESC)  AS revenue_per_hour_rank
FROM gold_agg_driver_daily a
JOIN gold_dim_driver dr ON dr.driver_key = a.driver_key
JOIN gold_dim_date d    ON d.date_key = a.pickup_date_key
WHERE a.driver_key <> -1
GROUP BY d.year_month, dr.driver_id;

CREATE OR REPLACE VIEW rpt_vw_vehicle_utilization AS
SELECT
    d.calendar_date,
    v.vehicle_id,
    s.shift_minutes,
    s.engaged_minutes,
    s.trips_in_shift,
    CAST(s.engaged_minutes / NULLIF(s.shift_minutes, 0) AS DECIMAL(9,4)) AS utilization_pct
FROM gold_fact_vehicle_shift s
JOIN gold_dim_vehicle v ON v.vehicle_key = s.vehicle_key
JOIN gold_dim_date d    ON d.date_key = s.shift_date_key;

-- Average trips per occurrence of (weekday, hour) across the selected range,
-- so a range containing three Mondays and two Sundays is compared fairly.
CREATE OR REPLACE VIEW rpt_vw_peak_demand AS
WITH days_in_range AS (
    SELECT d.day_of_week_iso, d.day_name, COUNT(*) AS day_occurrences
    FROM gold_dim_date d
    WHERE d.date_key BETWEEN (SELECT MIN(pickup_date_key) FROM gold_fact_trip)
                         AND (SELECT MAX(pickup_date_key) FROM gold_fact_trip)
    GROUP BY d.day_of_week_iso, d.day_name
),
hourly AS (
    SELECT d.day_of_week_iso, h.pickup_hour, SUM(h.trip_count) AS trips
    FROM gold_agg_hourly_demand h
    JOIN gold_dim_date d ON d.date_key = h.pickup_date_key
    GROUP BY d.day_of_week_iso, h.pickup_hour
)
SELECT
    r.day_of_week_iso,
    r.day_name,
    hr.hour_of_day,
    hr.day_part,
    COALESCE(x.trips, 0)                                                 AS total_trips,
    CAST(COALESCE(x.trips, 0) * 1.0 / r.day_occurrences AS DECIMAL(9,2)) AS avg_trips_per_day,
    DENSE_RANK() OVER (ORDER BY COALESCE(x.trips, 0) * 1.0 / r.day_occurrences DESC) AS demand_rank
FROM days_in_range r
CROSS JOIN gold_dim_hour hr
LEFT JOIN hourly x ON x.day_of_week_iso = r.day_of_week_iso AND x.pickup_hour = hr.hour_of_day;
