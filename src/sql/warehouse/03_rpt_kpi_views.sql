/* =============================================================================
   03_rpt_kpi_views.sql
   KPI views - the contract consumed by SQL users and by ad-hoc analysis.
   (The semantic model reads dw.* tables directly so Direct Lake can be used;
   these views express the same KPI definitions in SQL.)
   STATUS: reference T-SQL, not executed. A DuckDB equivalent with the same KPI
   formulas (tests/sql/kpi_views_duckdb.sql) is executed by tests/validate.py.
   ============================================================================= */

CREATE OR ALTER VIEW rpt.vw_kpi_daily AS
SELECT
    d.calendar_date,
    d.day_name,
    COUNT(f.trip_id)                                                        AS trip_count,
    SUM(f.gross_amount)                                                     AS gross_amount,
    SUM(f.operator_revenue)                                                 AS operator_revenue,
    SUM(f.estimated_cost)                                                   AS estimated_cost,
    SUM(f.estimated_profit)                                                 AS estimated_profit,
    CAST(SUM(f.operator_revenue) / NULLIF(COUNT(f.trip_id), 0) AS DECIMAL(12,2))         AS revenue_per_trip,
    CAST(SUM(f.estimated_profit) / NULLIF(SUM(f.operator_revenue), 0) AS DECIMAL(9,4))   AS est_profit_margin,
    CAST(SUM(f.tip_amount) / NULLIF(SUM(CASE WHEN pt.is_card = 1 THEN f.fare_amount END), 0) AS DECIMAL(9,4)) AS card_tip_rate,
    CAST(AVG(f.trip_distance_mi) AS DECIMAL(9,2))                           AS avg_trip_distance_mi,
    CAST(AVG(f.trip_duration_min) AS DECIMAL(9,2))                          AS avg_trip_duration_min
FROM dw.fact_trip f
JOIN dw.dim_date d          ON d.date_key = f.pickup_date_key
JOIN dw.dim_payment_type pt ON pt.payment_type_key = f.payment_type_key
GROUP BY d.calendar_date, d.day_name;
GO

CREATE OR ALTER VIEW rpt.vw_driver_performance AS
SELECT
    d.year_month,
    dr.driver_id,
    COUNT(*)                                                                AS trip_count,
    SUM(f.operator_revenue)                                                 AS operator_revenue,
    SUM(f.estimated_profit)                                                 AS estimated_profit,
    CAST(SUM(f.operator_revenue) / NULLIF(SUM(f.trip_duration_min) / 60.0, 0) AS DECIMAL(12,2)) AS revenue_per_engaged_hour,
    CAST(SUM(f.operator_revenue) / NULLIF(SUM(f.trip_distance_mi), 0) AS DECIMAL(12,2))        AS revenue_per_mile,
    CAST(SUM(f.tip_amount) / NULLIF(SUM(f.fare_amount), 0) AS DECIMAL(9,4))                     AS tip_rate,
    RANK() OVER (PARTITION BY d.year_month
                 ORDER BY SUM(f.operator_revenue) / NULLIF(SUM(f.trip_duration_min), 0) DESC)   AS revenue_per_hour_rank
FROM dw.fact_trip f
JOIN dw.dim_driver dr ON dr.driver_key = f.driver_key
JOIN dw.dim_date d    ON d.date_key = f.pickup_date_key
WHERE f.driver_key <> -1
GROUP BY d.year_month, dr.driver_id;
GO

CREATE OR ALTER VIEW rpt.vw_vehicle_utilization AS
SELECT
    d.calendar_date,
    v.vehicle_id,
    s.shift_minutes,
    s.engaged_minutes,
    s.trips_in_shift,
    CAST(s.engaged_minutes / NULLIF(s.shift_minutes, 0) AS DECIMAL(9,4))    AS utilization_pct
FROM dw.fact_vehicle_shift s
JOIN dw.dim_vehicle v ON v.vehicle_key = s.vehicle_key
JOIN dw.dim_date d    ON d.date_key = s.shift_date_key;
GO

CREATE OR ALTER VIEW rpt.vw_peak_demand AS
WITH days_in_range AS (
    SELECT d.day_of_week_iso, d.day_name, COUNT(*) AS day_occurrences
    FROM dw.dim_date d
    WHERE d.date_key BETWEEN (SELECT MIN(pickup_date_key) FROM dw.fact_trip)
                         AND (SELECT MAX(pickup_date_key) FROM dw.fact_trip)
    GROUP BY d.day_of_week_iso, d.day_name
),
hourly AS (
    SELECT d.day_of_week_iso, f.pickup_hour, COUNT(*) AS trips
    FROM dw.fact_trip f
    JOIN dw.dim_date d ON d.date_key = f.pickup_date_key
    GROUP BY d.day_of_week_iso, f.pickup_hour
)
SELECT
    r.day_of_week_iso,
    r.day_name,
    h.hour_of_day,
    h.day_part,
    COALESCE(x.trips, 0)                                                    AS total_trips,
    CAST(COALESCE(x.trips, 0) * 1.0 / r.day_occurrences AS DECIMAL(9,2))    AS avg_trips_per_day,
    DENSE_RANK() OVER (ORDER BY COALESCE(x.trips, 0) * 1.0 / r.day_occurrences DESC) AS demand_rank
FROM days_in_range r
CROSS JOIN dw.dim_hour h
LEFT JOIN hourly x ON x.day_of_week_iso = r.day_of_week_iso AND x.pickup_hour = h.hour_of_day;
GO
