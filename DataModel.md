# Data Model - Enterprise Transportation Analytics Platform

Kimball star schema in the gold layer (`gold_*` in the lakehouse, mirrored as `dw.*` in the Warehouse).

## 1. Entity-relationship diagram

```mermaid
erDiagram
    DIM_DATE ||--o{ FACT_TRIP : "pickup_date_key"
    DIM_HOUR ||--o{ FACT_TRIP : "pickup_hour"
    DIM_ZONE ||--o{ FACT_TRIP : "pickup_location_key (active)"
    DIM_ZONE ||--o{ FACT_TRIP : "dropoff_location_key (inactive)"
    DIM_DRIVER ||--o{ FACT_TRIP : "driver_key"
    DIM_VEHICLE ||--o{ FACT_TRIP : "vehicle_key"
    DIM_VENDOR ||--o{ FACT_TRIP : "vendor_key"
    DIM_PAYMENT_TYPE ||--o{ FACT_TRIP : "payment_type_key"
    DIM_RATE_CODE ||--o{ FACT_TRIP : "rate_code_key"
    DIM_DATE ||--o{ FACT_VEHICLE_SHIFT : "shift_date_key"
    DIM_VEHICLE ||--o{ FACT_VEHICLE_SHIFT : "vehicle_key"

    FACT_TRIP {
        string trip_id PK "sha2 natural key"
        int pickup_date_key FK
        int pickup_hour FK
        int pickup_location_key FK
        int dropoff_location_key FK
        bigint driver_key FK
        bigint vehicle_key FK
        int vendor_key FK
        int payment_type_key FK
        int rate_code_key FK
        decimal trip_distance_mi
        decimal trip_duration_min
        decimal gross_amount
        decimal operator_revenue
        decimal estimated_cost
        decimal estimated_profit
    }
    FACT_VEHICLE_SHIFT {
        bigint vehicle_key FK
        int shift_date_key FK
        decimal shift_minutes
        decimal engaged_minutes
        int trips_in_shift
    }
    DIM_DATE {
        int date_key PK
        date calendar_date
        string year_month
        string day_name
        int day_of_week_iso
    }
    DIM_HOUR {
        int hour_key PK
        string day_part
    }
    DIM_ZONE {
        int location_key PK
        string borough
        string zone_name
        string service_zone
    }
    DIM_DRIVER {
        bigint driver_key PK
        string driver_id
    }
    DIM_VEHICLE {
        bigint vehicle_key PK
        string vehicle_id
    }
    DIM_VENDOR {
        int vendor_key PK
        string vendor_name
    }
    DIM_PAYMENT_TYPE {
        int payment_type_key PK
        string payment_type_name
        bool is_card
    }
    DIM_RATE_CODE {
        int rate_code_key PK
        string rate_code_name
    }
```

## 2. Fact tables

### fact_trip (`gold_fact_trip` / `dw.fact_trip`)

- **Grain:** one row per valid, de-duplicated trip.
- **Primary key:** `trip_id` = SHA-256 of (`VendorID`, pickup timestamp, dropoff timestamp, `PULocationID`,
  `DOLocationID`). The source has no trip identifier; this natural key is stable across re-deliveries.
- **Change detection:** `row_hash` = hash of silver content hash + resolved driver/vehicle keys + cost. A
  fact row is rewritten only when this changes.
- **Measures (additive):** `fare_amount`, `extra_amount`, `tip_amount`, `tolls_amount`,
  `taxes_surcharges_amount`, `gross_amount`, `operator_revenue`, `estimated_cost`, `estimated_profit`,
  `trip_distance_mi`, `trip_duration_min`.
- **Derived columns:**
  - `taxes_surcharges_amount = mta_tax + improvement_surcharge + congestion_surcharge`
  - `operator_revenue = fare_amount + extra + tip_amount`
  - `estimated_cost = miles x cost_per_mile + minutes x cost_per_engaged_minute + card_fee_pct x total (card)`
  - `estimated_profit = operator_revenue - estimated_cost`

### fact_vehicle_shift (`gold_fact_vehicle_shift` / `dw.fact_vehicle_shift`)

- **Grain:** one row per vehicle per shift date (from the simulated shift feed).
- **Measures:** `shift_minutes`, `engaged_minutes` (trip minutes with pickup inside the shift, clipped at
  shift end), `trips_in_shift`, `operator_revenue_in_shift`.
- **Semi-additive note:** utilization must be computed as `SUM(engaged) / SUM(shift)`, never averaged.

### Aggregates

| Table | Grain | Purpose |
|---|---|---|
| `gold_agg_hourly_demand` | date x hour | Peak-demand analysis, SQL consumers |
| `gold_agg_driver_daily` | driver x date | Driver performance views; keeps Unknown driver so totals reconcile |

## 3. Dimension tables

| Dimension | Key | Type | Source | Unknown member |
|---|---|---|---|---|
| `dim_date` | `date_key` (yyyymmdd) | Static, generated 2023-2026 | `sequence()` | n/a (all trip dates covered; DQ check `FACT_FK_DATE`) |
| `dim_hour` | `hour_key` 0-23 | Static | generated | n/a |
| `dim_zone` | `location_key` = TLC `LocationID` | Type 1 | zone lookup | `-1` |
| `dim_driver` | `driver_key` (surrogate) | Type 1, stable keys | fleet telematics* | `-1` |
| `dim_vehicle` | `vehicle_key` (surrogate) | Type 1, stable keys | fleet telematics* + shifts* | `-1` |
| `dim_vendor` | `vendor_key` = `VendorID` | Static seed | TLC dictionary | `-1` |
| `dim_payment_type` | `payment_type_key` | Static seed | TLC dictionary | `-1` |
| `dim_rate_code` | `rate_code_key` | Static seed | TLC dictionary | `-1` |

\* Simulated enrichment.

**Surrogate key strategy.** Driver and vehicle keys are assigned as `MAX(existing key) + ROW_NUMBER()` for new
natural keys only, inside a `MERGE ... WHEN NOT MATCHED THEN INSERT`. Existing keys are never renumbered, so a
full reload of silver cannot break fact foreign keys. The test suite asserts a new driver gets exactly
`MAX + 1`.

**Why Type 1.** The sample has no attribute history worth tracking (driver/vehicle have only IDs). If driver
attributes such as depot or contract type are added, `dim_driver` becomes Type 2 with `valid_from`,
`valid_to`, `is_current`, and the fact lookup uses pickup date between the validity dates.

**Role-playing zone.** One `dim_zone` with an active pickup relationship and an inactive dropoff relationship;
dropoff analysis uses `USERELATIONSHIP` (measure `Dropoff Trip Count`).

## 4. Silver and bronze tables (summary)

| Table | Grain / key | Notes |
|---|---|---|
| `bronze_trips` | one row per source line | All STRING; `_source_file`, `_batch_id`, `_ingested_at`; append-only |
| `silver_trips` | `trip_id` | Typed; `row_hash`; `_silver_loaded_at` drives gold incremental scope |
| `silver_trips_quarantine` | (`row_hash`, `_batch_id`) | `dq_reasons` (`;`-separated rule codes), `raw_payload` |
| `silver_zone` | `location_id` | MERGE with delete of keys removed at source |
| `silver_fleet_trip_log` | (vendor, pickup ts, PU location) | Join key to trips (simulated) |
| `silver_fleet_shift` | (vehicle, shift date) | `shift_minutes` derived |
| `cfg_cost_assumption` | `assumption_id`, effective-dated | Illustrative cost parameters |

## 5. Source-to-target mapping (trips)

| Source column (assumed TLC layout) | Silver column | Rule |
|---|---|---|
| `VendorID` | `vendor_id` | TRY_CAST INT; NULL -> PARSE_ERROR |
| `tpep_pickup_datetime` | `pickup_ts`, `pickup_date` | TRY_CAST TIMESTAMP, no timezone conversion (local NYC time as recorded) |
| `tpep_dropoff_datetime` | `dropoff_ts` | must be after pickup and within 6 h |
| `passenger_count` | `passenger_count` | > 9 -> BAD_PASSENGERS |
| `trip_distance` | `trip_distance_mi` | 0-200 miles |
| `RatecodeID` | `rate_code_id` | lookup, unknown -> -1 in gold |
| `store_and_fwd_flag` | `store_and_fwd_flag` | upper/trim |
| `PULocationID` / `DOLocationID` | `pickup_location_id` / `dropoff_location_id` | must exist in zone lookup |
| `payment_type` | `payment_type_id` | lookup |
| `fare_amount`, `extra`, `mta_tax`, `tip_amount`, `tolls_amount`, `improvement_surcharge`, `congestion_surcharge`, `total_amount` | `*_amount` DECIMAL(12,2) | no negatives; total must equal sum of components within 0.05 |
