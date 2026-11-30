-- =============================================================================
-- 01_seed_config.sql
-- Static / configuration tables seeded with idempotent MERGE statements.
-- Engine: Fabric Spark SQL (Delta). Re-running produces no duplicates.
-- =============================================================================

-- ----------------------------------------------------------------------------
-- Cost assumptions. The Kaggle dataset has NO cost columns. Profit in this
-- platform is an ESTIMATE driven entirely by these illustrative parameters,
-- which a finance owner would maintain. Effective-dated so a change in
-- assumptions does not silently restate history (re-run gold to restate).
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS cfg_cost_assumption (
    assumption_id            INT,
    effective_from           DATE,
    effective_to             DATE,
    cost_per_mile            DECIMAL(9,4),   -- fuel + maintenance + depreciation per mile
    cost_per_engaged_minute  DECIMAL(9,4),   -- driver/lease cost allocated per engaged minute
    card_fee_pct             DECIMAL(9,4),   -- card processing fee on total_amount for card trips
    note                     STRING
) USING DELTA;

MERGE INTO cfg_cost_assumption t
USING (
    SELECT * FROM (VALUES
        (1, DATE '2000-01-01', DATE '2099-12-31', CAST(0.6200 AS DECIMAL(9,4)), CAST(0.3000 AS DECIMAL(9,4)), CAST(0.0300 AS DECIMAL(9,4)),
         'ILLUSTRATIVE assumption - not from dataset; replace with finance-owned values')
    ) AS v(assumption_id, effective_from, effective_to, cost_per_mile, cost_per_engaged_minute, card_fee_pct, note)
) s
ON t.assumption_id = s.assumption_id
WHEN MATCHED THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *;

-- ----------------------------------------------------------------------------
-- Code dimensions from the TLC yellow-taxi data dictionary (verify against the
-- dictionary version that matches the downloaded file). -1 = Unknown member.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gold_dim_payment_type (
    payment_type_key   INT,
    payment_type_name  STRING,
    is_card            BOOLEAN
) USING DELTA;

MERGE INTO gold_dim_payment_type t
USING (
    SELECT * FROM (VALUES
        (-1, 'Unknown',     false),
        (1,  'Credit card', true),
        (2,  'Cash',        false),
        (3,  'No charge',   false),
        (4,  'Dispute',     false),
        (5,  'Unknown',     false),
        (6,  'Voided trip', false)
    ) AS v(payment_type_key, payment_type_name, is_card)
) s
ON t.payment_type_key = s.payment_type_key
WHEN MATCHED THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *;

CREATE TABLE IF NOT EXISTS gold_dim_rate_code (
    rate_code_key   INT,
    rate_code_name  STRING
) USING DELTA;

MERGE INTO gold_dim_rate_code t
USING (
    SELECT * FROM (VALUES
        (-1, 'Unknown'),
        (1,  'Standard rate'),
        (2,  'JFK'),
        (3,  'Newark'),
        (4,  'Nassau or Westchester'),
        (5,  'Negotiated fare'),
        (6,  'Group ride'),
        (99, 'Null/unknown')
    ) AS v(rate_code_key, rate_code_name)
) s
ON t.rate_code_key = s.rate_code_key
WHEN MATCHED THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *;

CREATE TABLE IF NOT EXISTS gold_dim_vendor (
    vendor_key   INT,
    vendor_name  STRING
) USING DELTA;

MERGE INTO gold_dim_vendor t
USING (
    SELECT * FROM (VALUES
        (-1, 'Unknown'),
        (1,  'TPEP provider 1'),
        (2,  'TPEP provider 2')
    ) AS v(vendor_key, vendor_name)
) s
ON t.vendor_key = s.vendor_key
WHEN MATCHED THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *;

-- Unknown members for the slowly-growing dimensions
MERGE INTO gold_dim_zone t
USING (SELECT -1 AS location_key, -1 AS location_id, 'Unknown' AS borough, 'Unknown' AS zone_name, 'Unknown' AS service_zone) s
ON t.location_key = s.location_key
WHEN NOT MATCHED THEN INSERT *;

MERGE INTO gold_dim_driver t
USING (SELECT CAST(-1 AS BIGINT) AS driver_key, 'UNKNOWN' AS driver_id, CAST(NULL AS DATE) AS first_seen_date, current_timestamp AS _updated_at) s
ON t.driver_key = s.driver_key
WHEN NOT MATCHED THEN INSERT *;

MERGE INTO gold_dim_vehicle t
USING (SELECT CAST(-1 AS BIGINT) AS vehicle_key, 'UNKNOWN' AS vehicle_id, CAST(NULL AS DATE) AS first_seen_date, current_timestamp AS _updated_at) s
ON t.vehicle_key = s.vehicle_key
WHEN NOT MATCHED THEN INSERT *;
