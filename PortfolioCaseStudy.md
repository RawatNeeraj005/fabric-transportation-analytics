# Portfolio Case Study - Enterprise Transportation Analytics Platform

*Neeraj Rawat - Senior Analytics Engineer (Microsoft Fabric, Power BI)*

> Reference implementation on the public Kaggle dataset `diishasiing/revenue-for-cab-drivers` with a
> synthetic sample. The scenario is illustrative; no client, employer or real business result is implied.

## Context

A city taxi fleet (fictional scenario) receives daily trip files from its meter vendors. Finance, operations
and fleet management each maintain their own spreadsheets, and their revenue figures disagree. Nobody can
say which vehicles sit idle or how many drivers to schedule at 08:00 on a Thursday.

## My role

Designed and built the full data product as the sole analytics engineer: architecture, lakehouse
pipelines, data model, data-quality framework, Warehouse serving layer, semantic model and report design.

## Approach

1. **Agree definitions before building.** Wrote the KPI table first (README > KPIs): operator revenue
   excludes pass-through taxes and tolls; profit is explicitly *estimated* from a finance-owned cost table
   because the source has no cost data.
2. **Medallion on Fabric.** Bronze keeps raw strings plus lineage; silver types, de-duplicates and
   quarantines; gold publishes a star schema with stable surrogate keys and Unknown members.
3. **Make every hop re-runnable.** Watermarks plus content-hash `MERGE`; corrected re-sends update in place;
   late telematics re-resolve automatically.
4. **Fail closed on bad data.** A batch with more than 2% quarantined rows stops the pipeline and holds the
   watermark, so nothing is skipped.
5. **Serve two audiences.** Warehouse `rpt` views and SQL RLS for analysts; Direct Lake semantic model with
   model RLS for report users.
6. **Prove it without a cluster.** The lakehouse SQL files run unchanged (bar Delta clauses) in DuckDB;
   35 automated checks cover DQ, reconciliation, idempotency and incremental behaviour.

## Key decisions and trade-offs

| Decision | Alternative | Why |
|---|---|---|
| Natural-key hash `trip_id` | Source row number | Source has no ID; hash survives re-delivery |
| Stable `MAX+ROW_NUMBER` keys | Hash keys / identity | Small integers for VertiPaq, never renumbered on reload |
| Warehouse between gold and model | Model directly on lakehouse | SQL contract + RLS/CLS for SQL users; easy to drop if not needed |
| RLS in the model, not SQL endpoint | SQL RLS only | SQL RLS forces Direct Lake fallback to DirectQuery |
| Simulated telematics feed | Drop driver/vehicle KPIs | Shows the pattern honestly; clearly labelled as simulated |
| No daily partitions | Partition by date | Avoids small files at about 3M rows per month |

## Outcome

Delivered in this repository:

- Runnable pipeline logic validated on synthetic data: 463 bronze rows -> 445 valid trips, 15 quarantined
  with correct reason codes, 3 duplicates removed; 35/35 checks pass.
- Complete Fabric artifact set: pipeline JSON, 5 notebooks, 7 lakehouse SQL files, 4 Warehouse SQL files,
  DQ rules, TMDL semantic model with 28 measures and RLS, 5-page report design.

Expected outcomes once deployed on real data (targets, to be measured): a single agreed revenue number,
daily KPI pack available before 06:00, and shift planning based on normalised peak-demand data.

## What I would do next

- Deploy to a trial Fabric capacity with one real month of TLC data and record refresh times.
- Add `is_superseded` handling for trips that become invalid on re-send.
- Promote `dim_driver` to Type 2 once driver attributes (depot, contract type) exist.
- Add user-defined aggregations if trip-level Direct Lake queries exceed the latency target.
