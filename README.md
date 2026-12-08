# Enterprise Transportation Analytics Platform (Microsoft Fabric)

![Microsoft Fabric](https://img.shields.io/badge/Microsoft%20Fabric-Lakehouse%20%7C%20Warehouse-117865?style=flat) ![Power BI](https://img.shields.io/badge/Power%20BI-Direct%20Lake%20%7C%20TMDL-F2C811?style=flat&logo=powerbi&logoColor=black) ![PySpark](https://img.shields.io/badge/PySpark-Spark%20SQL-E25A1C?style=flat&logo=apachespark&logoColor=white) ![DuckDB](https://img.shields.io/badge/DuckDB-local%20tests-FFF000?style=flat&logo=duckdb&logoColor=black) ![Python](https://img.shields.io/badge/Python-pandas%20%7C%20PyYAML-3776AB?style=flat&logo=python&logoColor=white)

End-to-end Microsoft Fabric reference implementation for taxi / ride-hail trip analytics:
Data Factory -> Lakehouse (bronze / silver / gold) -> Warehouse -> Direct Lake semantic model -> Power BI.

> **Portfolio / reference implementation.** Built on the public Kaggle dataset
> [`diishasiing/revenue-for-cab-drivers`](https://www.kaggle.com/datasets/diishasiing/revenue-for-cab-drivers).
> The repository ships a small **synthetic** sample with the same column layout; it does not contain or
> claim results from the full dataset. Every number quoted below was computed by `tests/validate.py`
> on that synthetic sample and has no business meaning.

Author: **Neeraj Rawat** · AI-Driven Data & Analytics Architect · Microsoft Fabric Specialist · [Portfolio site](https://rawatneeraj005.github.io/) · [All projects](https://github.com/RawatNeeraj005)

---

## Executive Summary

A fleet operator needs one trusted view of revenue, estimated profit, driver productivity, vehicle
utilization and demand by hour. This repo shows how I would build that on Microsoft Fabric:

- **Medallion lakehouse** with schema-on-read bronze, validated silver with a **DQ quarantine**, and a
  **star-schema gold layer** with stable surrogate keys.
- **Incremental, idempotent loads** everywhere (watermarks + content-hash `MERGE`), proven by tests that
  re-run the pipeline and replay a corrected batch.
- **Warehouse serving layer** (T-SQL) with KPI views and row-level security.
- **Direct Lake semantic model** in TMDL with 28 documented DAX measures and dynamic RLS.
- **Executable validation**: the same lakehouse SQL files the notebooks run are executed locally in DuckDB
  against the sample; 35 automated checks pass (see [Implementation](#implementation)).

## 🧾 Project Summary

| Project Name | Tools / Technologies | Role | Domain | Data |
|---|---|---|---|---|
| Enterprise Transportation Analytics Platform (Microsoft Fabric) | Microsoft Fabric (Data Factory, Lakehouse, Warehouse, Direct Lake), PySpark / Spark SQL, T-SQL, Power BI (DAX, TMDL, RLS), DuckDB, Python (pandas, PyYAML) | Analytics Engineer & BI Architect (solo build) | Transportation / taxi and ride-hail fleet: revenue, estimated profit, driver and vehicle utilization, demand | `data/sample/` (synthetic): `trips_sample.csv` 463 trips, `taxi_zone_lookup_sample.csv` 20 zones, plus simulated telematics `fleet_trip_log_sample.csv` 432 rows and `fleet_shift_sample.csv` 200 rows; defects listed in `dq_injection_manifest.json`. |

## 🛠️ My Responsibilities

- Wrote the Fabric notebooks `src/notebooks/nb_00_common.py` to `nb_40_dq_checks.py`: bronze ingest with lineage, silver transform with quarantine, gold build, post-load DQ.
- Wrote the lakehouse Spark SQL (`src/sql/lakehouse/00..22`): DDL, cost-assumption config, silver trips with watermark + hash MERGE, gold dimensions, fact and aggregates.
- Built the Warehouse serving layer (`src/sql/warehouse/01..04`): tables, ETL procedures, `rpt` KPI views and RLS.
- Authored the Direct Lake semantic model in TMDL (`src/semantic-model/`): 28 DAX measures and the `Vendor Scope` dynamic RLS role.
- Declared DQ rules in `src/dq/dq_rules.yaml` and wrote `tests/validate.py`, which executes the same lakehouse SQL in DuckDB: 35 checks including idempotent re-run, incremental replay and late-arriving telematics.
- Defined orchestration in `src/pipeline/pl_transport_daily.json` and rendered mockups with `screenshots/mockups/generate_mockups.py`.

## 🧗 Challenges & How I Solved Them

| Challenge | How I solved it |
|---|---|
| Testing Spark SQL without a Spark cluster | Kept transformations in versioned SQL files that DuckDB also executes (`tests/validate.py`, `tests/sql/kpi_views_duckdb.sql`) |
| Reloads must not renumber surrogate keys | `MAX(key) + ROW_NUMBER()` for new members only; validator checks old keys are untouched |
| Telematics arrive after the trips | Trips land on Unknown driver `-1` and are re-resolved on the next run; totals reconcile throughout |
| A failed DQ batch must not be skipped forever | Batch DQ gate holds the watermark so the batch is re-processed after the fix |
| SQL-endpoint RLS forces Direct Lake fallback | Power BI RLS defined in the semantic model; SQL RLS kept for SQL users |

## 🧰 Tech Used

| Category | Tools |
|---|---|
| Platform (design, not deployed) | Microsoft Fabric Data Factory, Lakehouse (Delta), Warehouse |
| Data engineering | PySpark, Spark SQL, T-SQL (procedures, views, RLS) |
| Semantic model / BI | Power BI Direct Lake model in TMDL, DAX, dynamic RLS |
| Testing / tooling | DuckDB, Python (pandas, PyYAML), matplotlib mockups |

## Business Problem

Trip records arrive daily from vehicle meters. Operations, finance and fleet managers each compute
"revenue" differently (with or without tolls, taxes, tips), cannot see which drivers or vehicles are
under-used, and staff shifts without reliable peak-hour data. Bad records (negative fares, impossible
durations, unknown zones) silently distort totals.

Decisions this platform supports:

| Stakeholder | Decision | KPI |
|---|---|---|
| Finance | Is the fleet profitable after variable cost? | Operator Revenue, Estimated Profit, Margin |
| Operations | When to add or cut shifts | Peak Demand Hours, Avg Trips per Day |
| Fleet manager | Which vehicles are idle, which to redeploy | Vehicle Utilization % |
| Driver lead | Coaching and incentives | Revenue per Engaged Hour, Driver Rank |
| Data owner | Is the data trustworthy today? | Quarantine rate, Telematics Coverage % |

## Architecture

```mermaid
flowchart LR
    SRC[Trip files CSV<br/>zone lookup<br/>fleet telematics*] --> ADF[Data Factory<br/>pl_transport_daily]
    ADF --> LND[Lakehouse Files<br/>landing/]
    LND --> BR[Bronze Delta<br/>all STRING + lineage]
    BR --> SV[Silver Delta<br/>typed, deduped]
    BR -. failed rules .-> Q[silver_trips_quarantine]
    SV --> GD[Gold Delta<br/>star schema + aggregates]
    GD --> DQ{Post-load DQ<br/>dq_rules.yaml}
    DQ --> WH[Warehouse<br/>dw + rpt views + RLS]
    WH --> SM[Direct Lake<br/>semantic model]
    SM --> PBI[Power BI report<br/>5 pages]
```

\* Fleet telematics (driver / vehicle / shift) is **simulated enrichment**; the public trip data has no
driver or vehicle identifiers. Full detail: [Architecture.md](Architecture.md).

## Data Engineering Design

| Layer | Object | Load pattern | Key rules |
|---|---|---|---|
| Landing | `Files/landing/<entity>/` | Copy activity, wildcard + modified-date filter | Raw files kept for replay |
| Bronze | `bronze_trips`, `bronze_*` | Append, file-level idempotency (skip already-ingested file) | All columns STRING, `_source_file`, `_batch_id`, `_ingested_at`, schema-drift guard |
| Silver | `silver_trips` | Watermark on `_ingested_at`, `MERGE` on `trip_id` when `row_hash` changed | `TRY_CAST`, dedup latest-wins, 7 DQ rules, quarantine table, batch DQ gate (holds watermark) |
| Gold | `gold_dim_*`, `gold_fact_trip`, `gold_fact_vehicle_shift`, `gold_agg_*` | `MERGE`; dimensions get stable keys (`MAX+ROW_NUMBER`, never renumbered) | Unknown member `-1`, late-arriving telematics re-resolved each run |
| Warehouse | `dw.*`, `rpt.*` | Watermark on `_gold_loaded_at`, DELETE+INSERT changed keys in a transaction | NOT ENFORCED PKs, KPI views, SQL RLS + CLS |
| Semantic | Direct Lake model | Framing refresh from pipeline | Measures only, single-direction relationships, dynamic RLS |

Details: [TechnicalDesign.md](TechnicalDesign.md).

## Data Model

Star schema with two facts sharing conformed Date and Vehicle dimensions.

- **Facts:** `fact_trip` (one row per valid trip), `fact_vehicle_shift` (one row per vehicle per shift day).
- **Dimensions:** Date, Hour, Zone (role-playing pickup/dropoff), Driver, Vehicle, Vendor, Payment Type, Rate Code.
- **Aggregates:** `agg_hourly_demand` (date x hour), `agg_driver_daily` (driver x date).

ERD and column-level definitions: [DataModel.md](DataModel.md).

## Implementation

### Implementation Guide (reproduce locally)

Requires Python 3.11+ (tested with Python 3.13.17 on Windows).

```bash
cd fabric-transportation-analytics
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt          # duckdb, pandas, pyyaml
python data/generate_sample.py           # writes data/sample/*.csv (seeded, deterministic)
python tests/validate.py                 # runs src/sql/lakehouse/*.sql in DuckDB + 35 checks
```

What `tests/validate.py` does (output of my run: [tests/last_run_output.txt](tests/last_run_output.txt)):

1. Regenerates the sample and checks the bytes are identical (seed determinism).
2. Loads the CSVs into bronze tables and runs **the same SQL files the Fabric notebooks run**
   (`00_ddl` -> `01_seed_config` -> `10/11_silver` -> `20/21/22_gold`). The harness only strips Delta-only
   clauses and adds five small macros that emulate Spark functions (`sha2`, `unix_timestamp`,
   `date_format`, `sequence`, `explode`).
3. Asserts: every injected defect is quarantined with the right rule code, fact grain is unique, no orphan
   keys, revenue reconciles silver -> gold, aggregates reconcile to the fact, and an **independent pandas
   recomputation** matches the SQL totals.
4. Re-runs the whole pipeline and asserts **nothing changes** (idempotency), then ingests a second batch
   (2 corrected re-sends, 5 new trips, 4 late telematics matches) and asserts in-place updates, appends and
   Unknown-driver re-resolution.
5. Runs every `post_load_checks` rule in `src/dq/dq_rules.yaml` and the DuckDB equivalent of the Warehouse
   KPI views.

Result on the synthetic sample: **35/35 checks passed**; 463 bronze rows -> 445 silver + 15 quarantined
+ 3 duplicates removed.

### Deploy to Fabric (manual steps, not automated in this repo)

1. Create workspace, lakehouse `lh_transport`, warehouse `wh_transport`.
2. Upload `src/sql/lakehouse/` to `Files/sql/lakehouse/` and `src/dq/dq_rules.yaml` to `Files/config/`.
3. Import `src/notebooks/*.py`, attach `lh_transport` as default lakehouse.
4. Run `src/sql/warehouse/01..04` in the warehouse.
5. Create the pipeline from `src/pipeline/pl_transport_daily.json` (replace `<...-guid>` placeholders).
6. Deploy `src/semantic-model/` with Fabric Git integration or Tabular Editor; build the report per [PowerBI.md](PowerBI.md).

**Not executed in this repo:** PySpark notebooks, Warehouse T-SQL, pipeline JSON and TMDL were written to
Fabric conventions but not deployed (no Fabric workspace is used for this portfolio). Their logic is covered
by the executed DuckDB equivalents described above.

### Dashboard mockups

These PNGs are design mockups, not Power BI screenshots. They follow the page layouts in the dashboard design doc and every number on them is computed from the synthetic sample by `screenshots/mockups/generate_mockups.py`, which runs the lakehouse SQL in `src/sql/lakehouse/` and the KPI views in `tests/sql/kpi_views_duckdb.sql`, run in DuckDB with the `tests/validate.py` harness (first batch only). The canvas is deliberately neutral (no product UI, logos or fonts) and each image carries a "Design mockup - synthetic sample data" footer. Charts follow a shared standard: one value axis per chart, so dual-axis visuals in the design doc are drawn as stacked single-axis panels, and pie tiles as segmented bars.

```bash
pip install -r requirements.txt matplotlib
python screenshots/mockups/generate_mockups.py   # writes screenshots/mockups/*.png (3200 x 1800, 16:9)
```

**Page 1 - Executive Overview**

![Page 1 - Executive Overview - design mockup](screenshots/mockups/pbi_mock_01_executive_overview.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

**Page 2 - Driver Performance**

![Page 2 - Driver Performance - design mockup](screenshots/mockups/pbi_mock_02_driver_performance.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

**Page 3 - Fleet Utilization**

![Page 3 - Fleet Utilization - design mockup](screenshots/mockups/pbi_mock_03_fleet_utilization.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

**Page 4 - Demand and Peak Hours heatmap**

![Page 4 - Demand and Peak Hours heatmap - design mockup](screenshots/mockups/pbi_mock_04_demand_peak_hours.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

## KPIs

| KPI | Definition / formula | Grain | Notes |
|---|---|---|---|
| Revenue (Operator Revenue) | `SUM(fare_amount + extra + tip_amount)` | trip | Excludes tolls and pass-through taxes/surcharges (`mta_tax`, `improvement_surcharge`, `congestion_surcharge`). `Gross Amount = SUM(total_amount)` is also exposed. |
| Profit (Estimated) | `Operator Revenue - Estimated Cost`; cost = `miles x cost_per_mile + engaged_minutes x cost_per_engaged_minute + card_fee_pct x total_amount (card trips)` | trip | **Assumption:** the dataset has no cost data. Parameters live in `cfg_cost_assumption` (illustrative defaults 0.62 / 0.30 / 3%) and must be replaced by finance-owned values. |
| Trip Count | `COUNTROWS(fact_trip)` | trip | Valid trips only (quarantined rows excluded). |
| Revenue per Trip | `Operator Revenue / Trip Count` | any | |
| Driver Performance | `Revenue per Engaged Hour = Operator Revenue / (SUM(trip_duration_min)/60)`; rank within period; tip rate; trips per driver per day | driver x period | Requires simulated telematics; Unknown driver (`-1`) excluded from rankings, kept in totals. |
| Vehicle Utilization | `SUM(engaged minutes inside shift) / SUM(shift minutes)` | vehicle x day | Ratio of sums, not average of ratios. Requires simulated shift data. |
| Peak Demand Hours | Trips per (weekday, hour) / number of occurrences of that weekday in range; dense rank | weekday x hour | Fair comparison when a range has unequal counts of each weekday. |

On the synthetic sample (after batch 2) the validation run computed: 450 trips, operator revenue 7,028.25,
estimated profit 4,661.70, revenue per trip 15.62. These are artifacts of the generator, shown only to prove
the pipeline runs; vehicle utilization is very low (2.0%) because the sample is sparse by design.

## Business Value / Impact

What the solution enables (expected outcomes, not measured results):

- **One revenue definition** across finance and operations, with pass-throughs separated - removes
  reconciliation debates.
- **Profit visibility** with explicit, effective-dated cost assumptions that finance can tune.
- **Shift planning** from peak-demand heatmaps normalised per weekday occurrence.
- **Fleet right-sizing** from vehicle utilization at vehicle-day grain.
- **Trust**: bad records are quarantined with reason codes, not silently included; the pipeline fails
  closed when the quarantine rate exceeds 2% and notifies the team.
- Target (to validate after deployment): daily refresh complete before 06:00 local time; zero manual
  reconciliation steps for the daily KPI pack.

## Lessons Learned

- **Write transformation SQL once, test it locally.** Keeping silver/gold logic in versioned Spark SQL files
  that DuckDB can also execute gave fast, real tests without a Spark cluster.
- **Stable surrogate keys matter more than elegant ones.** `MAX(key) + ROW_NUMBER()` for new members only
  means a reload never renumbers keys and breaks the fact or report bookmarks.
- **Unknown members beat inner joins.** Late telematics land as driver `-1` and are re-resolved on the next
  run; totals reconcile the whole time.
- **Hold the watermark on a failed DQ gate** so the batch is re-processed after the fix, instead of being
  skipped forever.
- **Direct Lake and SQL RLS do not mix well**: SQL-endpoint RLS forces DirectQuery fallback, so RLS for
  Power BI is defined in the semantic model.
- **Public trip data has no cost, driver or vehicle data.** Say so, model the gap explicitly (config table,
  simulated feed, Unknown member) rather than inventing numbers.

## 🎯 Key Takeaways

- Write transformation SQL once and execute it locally to get real tests.
- Stable surrogate keys and Unknown members keep facts and reports reconciled.
- Model data gaps (cost, driver, vehicle) explicitly rather than inventing numbers.

## Dataset Information

- **Kaggle slug:** `diishasiing/revenue-for-cab-drivers` (title on Kaggle: "NYC Taxi Fare Dataset")
- **URL:** https://www.kaggle.com/datasets/diishasiing/revenue-for-cab-drivers
- **Licence:** see Kaggle page (the Kaggle API metadata listed Apache 2.0 when checked on 2026-11-30).
- **What was verified:** via the public Kaggle API metadata - one file `data.csv` (about 594 MB) and a
  description listing pickup/drop-off times, passenger count, trip distance, pickup/drop-off location IDs,
  fare, tips, tolls, surcharges, payment type, congestion surcharge and rate code.
- **What was assumed (schema assumed - verify after download):** exact column names follow the NYC TLC
  yellow-taxi layout (`VendorID`, `tpep_pickup_datetime`, ..., `congestion_surcharge`). The Kaggle column
  list could not be read without authentication.
- **Not in the dataset:** cost, driver ID, vehicle ID, shifts, zone names. Zone names come from the public
  TLC zone lookup in production; this repo uses a synthetic stand-in. Driver/vehicle/shift data is simulated.
- **Sample:** `data/sample/` is synthetic, generated by `data/generate_sample.py` (seed 20240101), with
  deliberately injected defects listed in `dq_injection_manifest.json`.

## Repository Structure

```
fabric-transportation-analytics/
|-- README.md                  this file
|-- Architecture.md            Fabric architecture, components, environments, security
|-- DataModel.md               star schema ERD, facts, dimensions, grain, keys
|-- TechnicalDesign.md         pipeline, notebooks, SQL, incremental/idempotency, DQ framework, performance
|-- PowerBI.md                 semantic model, DAX measures, RLS, page-by-page dashboard design
|-- PortfolioCaseStudy.md      narrative case study (problem -> approach -> decisions -> outcome)
|-- requirements.txt           local validation dependencies
|-- data/
|   |-- generate_sample.py     seeded synthetic data generator
|   `-- sample/                trips, zone lookup, fleet log, fleet shifts, DQ manifest
|-- src/
|   |-- pipeline/              pl_transport_daily.json (Data Factory, illustrative)
|   |-- notebooks/             nb_00_common, nb_10_bronze, nb_20_silver, nb_30_gold, nb_40_dq (PySpark)
|   |-- sql/lakehouse/         Spark SQL: DDL, config seeds, silver, gold (executed by tests)
|   |-- sql/warehouse/         T-SQL: schemas/tables, ETL procs, KPI views, RLS
|   |-- dq/dq_rules.yaml       row rules + post-load checks
|   `-- semantic-model/        TMDL: tables, relationships, measures, RLS role
|-- tests/
|   |-- validate.py            end-to-end DuckDB validation (35 checks)
|   |-- sql/kpi_views_duckdb.sql
|   `-- last_run_output.txt    output of the last local run
|-- screenshots/README.md      screenshots to capture + wireframes; mockups/ = rendered design mockups
|-- LICENSE                    MIT
`-- .gitignore
```

Related repos: [fabric-retail-analytics](https://github.com/RawatNeeraj005/fabric-retail-analytics) |
[architecture-gallery](https://github.com/RawatNeeraj005/architecture-gallery)

---
<sub>Part of <b>Neeraj Rawat's</b> data & AI portfolio. Hands-on implementations live on <a href="https://github.com/RawatNeeraj005">RawatNeeraj005</a>; flagship reference architectures (Microsoft Fabric, AI conversational BI, manufacturing, AWS) live on <a href="https://github.com/NeerajRawatDataAnalyst">NeerajRawatDataAnalyst</a>. All datasets in this repository are synthetic or public samples; no employer or client data is used.</sub>
