# Technical Design - Enterprise Transportation Analytics Platform

Covers the Data Factory pipeline, notebook design, SQL transformations, incremental/idempotent loading, the
data-quality framework, performance and operations. Status of each artifact:

| Artifact | Path | Status |
|---|---|---|
| Lakehouse Spark SQL | `src/sql/lakehouse/*.sql` | **Executed** locally in DuckDB by `tests/validate.py` |
| DQ rules | `src/dq/dq_rules.yaml` | **Executed** (post-load checks) by `tests/validate.py` |
| Warehouse KPI view logic | `tests/sql/kpi_views_duckdb.sql` | **Executed** (DuckDB equivalent of `03_rpt_kpi_views.sql`) |
| PySpark notebooks | `src/notebooks/*.py` | Written to Fabric conventions, not executed |
| Warehouse T-SQL | `src/sql/warehouse/*.sql` | Written to Fabric Warehouse conventions, not executed |
| Pipeline JSON | `src/pipeline/pl_transport_daily.json` | Illustrative definition (valid JSON), not deployed |
| Semantic model | `src/semantic-model/definition/` | Hand-authored TMDL, not deployed |

## 1. Data Factory pipeline (`pl_transport_daily`)

```mermaid
flowchart TB
    A[Set batch_id<br/>yyyyMMdd_runId] --> B[Copy source files to landing<br/>retry 2]
    B --> C[Get landed files]
    C --> D[ForEach file - batch 4<br/>nb_10_bronze_ingest]
    D --> E[nb_20_silver_transform<br/>DQ gate]
    E --> F[nb_30_gold_build]
    F --> G[nb_40_dq_checks]
    G --> H[usp_load_all - Warehouse]
    H --> I[Semantic model refresh<br/>Direct Lake framing]
    E -. Failed .-> X[Teams alert]
    F -. Failed .-> X
    G -. Failed .-> X
    H -. Failed .-> X
```

| Parameter | Default | Purpose |
|---|---|---|
| `run_date` | empty (= `utcNow()`) | Backfill a specific day |
| `source_container_path` | `nyc-taxi/incoming` | Source folder |
| `max_quarantine_pct` | `2.0` | DQ gate threshold passed to silver |

Retry policy: copy and bronze retry (transient I/O); silver does not retry (a DQ failure is not transient);
gold and Warehouse retry once.

## 2. Notebook design

| Notebook | Inputs | Outputs | Key behaviour |
|---|---|---|---|
| `nb_00_common` | - | helpers | `run_sql_file` (statement splitter shared with tests), watermark get/set (forward-only MERGE), run log |
| `nb_10_bronze_ingest` | one landed file | `bronze_<entity>` | Explicit STRING schema; schema-drift guard (unexpected header columns fail fast); file-level idempotency (skip if `_source_file` already present) |
| `nb_20_silver_transform` | bronze rows after watermark | `silver_*`, quarantine | Runs `01_seed_config`, `10_silver_reference`, `11_silver_trips`; computes batch quarantine %; **does not advance the watermark if the gate fails** |
| `nb_30_gold_build` | silver rows after gold watermark | `gold_*` | Runs `20/21/22`; OPTIMIZE / ZORDER on touched tables |
| `nb_40_dq_checks` | gold | `dq_check_results` | Executes `post_load_checks`; `error` fails pipeline, `warn` notifies |

Design choice: **transformation logic lives in SQL files, notebooks only orchestrate.** This keeps logic
reviewable in pull requests and testable without Spark.

## 3. SQL transformations

### Silver (`11_silver_trips.sql`)

1. `vw_trips_typed` - `TRY_CAST` every column, build `trip_id` (natural-key hash), `row_hash` (all business
   columns) and `raw_payload`.
2. `vw_trips_dedup` - `ROW_NUMBER() OVER (PARTITION BY trip_id ORDER BY _ingested_at DESC, ...)`; latest wins.
3. `vw_trips_validated` - evaluates rule codes into `dq_reasons` with `concat_ws(';', CASE ... END, ...)`.
4. `MERGE INTO silver_trips ... WHEN MATCHED AND t.row_hash <> s.row_hash THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *`.
5. `MERGE INTO silver_trips_quarantine ON (row_hash, _batch_id) WHEN NOT MATCHED THEN INSERT *` (idempotent re-runs).

### Gold

- `20_gold_dimensions.sql` - date/hour generated; zone Type 1 MERGE; driver/vehicle stable keys.
- `21_gold_fact_trip.sql` - source scope = silver rows after watermark **OR** fact rows on Unknown driver
  **OR** trips not yet in the fact. Joins to all dims with `COALESCE(key, -1)`; computes revenue/cost/profit;
  MERGE on `trip_id` with hash comparison.
- `22_gold_aggregates.sql` - vehicle-shift fact and aggregates rebuilt from the fact (small). At full volume,
  switch to `replaceWhere` on the affected `pickup_date_key` range.

### Warehouse (`src/sql/warehouse/`)

- `01_schemas_tables.sql` - `etl`, `dw`, `rpt` schemas; NOT ENFORCED primary keys; VARCHAR / DATETIME2(6).
- `02_etl_procedures.sql` - `usp_load_fact_trip`: stage rows with `_gold_loaded_at > watermark`, then
  DELETE matching keys + INSERT in one transaction, advance watermark in the same transaction, TRY/CATCH with
  rollback and logging.
- `03_rpt_kpi_views.sql` - daily KPIs, driver performance with `RANK()`, vehicle utilization, peak demand
  normalised by weekday occurrences.
- `04_security_rls.sql` - inline TVF predicate + security policy on `vendor_key`; CLS example.

## 4. Incremental loading and idempotency

| Hop | Change detection | Idempotency mechanism | Proven by test |
|---|---|---|---|
| Landing -> bronze | file name | skip if `_source_file` already ingested | n/a (notebook) |
| Bronze -> silver | `_ingested_at > watermark` | MERGE on `trip_id`, update only if `row_hash` differs | "idempotent re-run" checks |
| Corrected re-send | same `trip_id`, new `row_hash` | MERGE update in place | "corrected re-send updated in place" |
| Late telematics | fact row with `driver_key = -1` | re-resolved every run | "late-arriving telematics re-resolve Unknown driver" |
| Silver -> gold | `_silver_loaded_at > watermark` | MERGE on `trip_id` with fact `row_hash` | "no fact row rewritten" |
| Gold -> Warehouse | `_gold_loaded_at > watermark` | DELETE+INSERT changed keys in one transaction | (T-SQL, not executed) |

Watermarks are only advanced after the step succeeds and only move forward (`WHEN MATCHED AND s.watermark_ts > t.watermark_ts`).

Known limitation (documented, not solved): a trip that was valid earlier and is re-sent with a now-invalid
value goes to quarantine but the older valid version stays in silver. Production fix: on quarantine of an
existing `trip_id`, flag the silver row `is_superseded = true` and exclude it in gold.

## 5. Data-quality framework

```mermaid
flowchart LR
    B[bronze row] --> T[typed + hashed]
    T --> D{duplicate<br/>trip_id?}
    D -- older copy --> X[dropped<br/>latest wins]
    D -- latest --> R{row rules}
    R -- any rule fails --> Q[quarantine<br/>dq_reasons, raw_payload]
    R -- pass --> S[silver_trips]
    Q --> G1{batch quarantine<br/>> 2%?}
    G1 -- yes --> F[fail run<br/>hold watermark<br/>alert]
    S --> GOLD[gold] --> PC{post-load checks}
    PC -- error --> F
    PC -- warn --> N[notify]
```

**Row rules** (silver, quarantine on failure): `PARSE_ERROR`, `NEG_AMOUNT`, `BAD_DURATION`, `BAD_DISTANCE`,
`BAD_PASSENGERS`, `UNKNOWN_ZONE`, `TOTAL_MISMATCH`; plus `DUPLICATE` (dedup, not quarantine).

**Post-load checks** (gold, from `dq_rules.yaml`): PK uniqueness, FK integrity (zone, date, driver),
silver-gold row count, revenue reconciliation, profit identity, utilization range (`error`); Unknown-driver
rate and negative-profit trips (`warn`).

**Evidence on the synthetic sample** (from `tests/last_run_output.txt`): the generator injected 5 negative
amounts, 4 bad durations, 3 unknown zones, 3 bad distances and 3 exact duplicates; the pipeline quarantined
exactly 15 rows with matching reason codes and removed the 3 duplicates. All `error` post-load checks passed.

**Operating the quarantine.** `silver_trips_quarantine` is reviewed daily from the Data Quality report page;
fixes are made at source and re-sent (the re-send becomes a new row_hash and flows through normally).
Retention: 13 months.

## 6. Performance notes

- **Bronze all-STRING** avoids ingestion failures and schema inference cost; typing once in silver.
- **No daily partitioning of silver/gold** at about 3M rows per month - it would create small files. Use
  V-Order (default in Fabric) and `OPTIMIZE ... ZORDER BY (pickup_date_key)`; revisit monthly partitioning
  above roughly 1B rows.
- **MERGE scoping**: source sets are limited by watermark so MERGE touches only changed files; target
  predicates on `trip_id` benefit from Z-ordering.
- **Hash-based change detection** prevents rewriting unchanged rows (fewer Delta versions, smaller Direct
  Lake framing deltas).
- **Direct Lake**: keep facts narrow (keys + numeric measures), hide high-cardinality columns (`trip_id`,
  timestamps) from report use, avoid calculated columns, and keep RLS in the model (SQL-endpoint RLS forces
  DirectQuery fallback).
- **Aggregates** (`agg_hourly_demand`, `agg_driver_daily`) serve SQL consumers cheaply; the model can add
  them as user-defined aggregations if trip-level queries become slow.
- **Warehouse**: statistics are auto-created; staged changed rows (`etl.stg_fact_trip`) avoid repeated
  cross-database scans.

## 7. Operations and monitoring

| Signal | Where | Action |
|---|---|---|
| Pipeline failure | Teams alert activity | Check `etl_run_log` and `dq_check_results` for the run id |
| Quarantine rate | `etl_run_log` step `dq_gate`, DQ report page | > 2% fails the run |
| Telematics coverage | `Telematics Coverage %` measure, `UNKNOWN_DRIVER_RATE` warn | Escalate to fleet systems owner |
| Freshness | `MAX(_gold_loaded_at)` vs now, shown on report | Alert if older than 26 h |
| Capacity | Fabric Capacity Metrics app | Schedule heavy OPTIMIZE off-peak |

Backfill: run the pipeline with `run_date`; reprocessing is safe because every hop is idempotent.
