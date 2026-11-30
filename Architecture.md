# Architecture - Enterprise Transportation Analytics Platform

Reference architecture on Microsoft Fabric. Portfolio implementation on a public Kaggle dataset with a
synthetic sample; Fabric items are described as designed, not as deployed.

## 1. End-to-end flow

```mermaid
flowchart TB
    subgraph Sources
        S1[Trip files<br/>data.csv - TLC yellow layout]
        S2[Zone lookup<br/>TLC reference CSV]
        S3[Fleet telematics<br/>driver / vehicle per trip*]
        S4[Fleet shifts<br/>vehicle shift windows*]
    end

    subgraph DF[Data Factory - pl_transport_daily]
        C1[Copy activity<br/>ADLS/HTTP -> Files/landing]
        N1[nb_10_bronze_ingest<br/>ForEach file]
        N2[nb_20_silver_transform<br/>DQ gate]
        N3[nb_30_gold_build]
        N4[nb_40_dq_checks]
        P1[usp_load_all<br/>Warehouse]
        R1[Semantic model refresh]
        AL[Teams alert on failure]
    end

    subgraph LH[Lakehouse lh_transport - OneLake Delta]
        L0[(Files/landing)]
        B[(Bronze<br/>bronze_*)]
        SV[(Silver<br/>silver_trips<br/>silver_zone<br/>silver_fleet_*)]
        QZ[(silver_trips_quarantine)]
        G[(Gold<br/>dims, facts, aggregates)]
        CTL[(etl_watermark<br/>etl_run_log<br/>dq_check_results)]
    end

    subgraph WH[Warehouse wh_transport]
        DW[(dw.* star schema)]
        RPT[rpt.* KPI views]
        SEC[sec.* RLS policy]
    end

    subgraph BI[Power BI]
        SM[Direct Lake semantic model<br/>TMDL, RLS role]
        REP[Report - 5 pages]
    end

    S1 & S2 & S3 & S4 --> C1 --> L0
    L0 --> N1 --> B
    B --> N2 --> SV
    N2 -.-> QZ
    SV --> N3 --> G
    G --> N4
    N4 --> P1 --> DW --> RPT
    SEC -.-> DW
    DW --> SM --> REP
    P1 --> R1 --> SM
    N2 & N3 & N4 & P1 -. fail .-> AL
    N1 & N2 & N3 & N4 -.-> CTL
```

\* Simulated enrichment. The public dataset has no driver, vehicle or shift data.

## 2. Component responsibilities

| Component | Fabric item | Responsibility |
|---|---|---|
| Ingestion | Data Factory pipeline | Orchestration, retries, parameters (`run_date`, `max_quarantine_pct`), failure alerting |
| Landing | Lakehouse Files | Immutable raw files, kept for replay and audit |
| Bronze | Lakehouse Delta tables | Raw rows as STRING + lineage columns; append-only; never fails on bad values |
| Silver | Lakehouse Delta tables | Typed, de-duplicated, validated; quarantine for failing rows |
| Gold | Lakehouse Delta tables | Star schema, business definitions (revenue, cost, profit), aggregates |
| Serving | Warehouse | T-SQL contract (`rpt` views), SQL RLS and column-level security for SQL consumers |
| Semantic | Direct Lake semantic model | KPI measures, relationships, model RLS for report users |
| Reporting | Power BI report | Executive, driver, fleet, demand and data-quality pages |
| Control | `etl_watermark`, `etl_run_log`, `dq_check_results`, `etl.load_log` | Incremental state, audit, DQ history |

## 3. Why a Warehouse between gold and the model

Gold Delta tables could feed Direct Lake directly. The Warehouse is kept because:

- SQL consumers (finance analysts, downstream extracts) need a stable T-SQL contract with RLS/CLS.
- `rpt` views document KPI formulas in SQL, independent of DAX.
- Transactional DELETE+INSERT gives readers a consistent snapshot per load.

Trade-off: one extra hop and storage copy. For a lakehouse-only variant, point the semantic model's
`DatabaseQuery` expression at the lakehouse SQL endpoint and skip `usp_load_all`; the model is unchanged.

## 4. Environments and deployment

| Environment | Workspace | Data | Promotion |
|---|---|---|---|
| DEV | `ws_transport_dev` | Synthetic sample + small real extract | Git-integrated (feature branches) |
| TEST | `ws_transport_test` | One month of real data | Deployment pipeline, rule-based connection swap |
| PROD | `ws_transport_prod` | Full history | Deployment pipeline after approval |

- Notebooks, pipeline and semantic model stored in Git (Fabric Git integration); SQL files deployed to
  `Files/sql/` by CI.
- `tests/validate.py` runs in CI on every pull request (no Fabric needed).
- Secrets: connections use workspace identity / managed connections; no keys in notebooks or JSON.

## 5. Security

| Layer | Control |
|---|---|
| Workspace | Entra ID groups: Admin (platform team), Contributor (engineers), Viewer (none - consumers use the app) |
| Lakehouse / OneLake | Engineers only; OneLake data access roles to restrict quarantine table (raw payload) |
| Warehouse | `sec.vendor_policy` RLS on `dw.fact_trip`; CLS denies cost/profit columns to ops analysts |
| Semantic model | `Vendor Scope` dynamic RLS role (UPN -> vendor); model connects with a fixed identity so Direct Lake is preserved |
| Report | Published via Power BI app with audience groups |

## 6. Non-functional targets (design targets, not measured)

| Area | Target |
|---|---|
| Freshness | Daily batch complete before 06:00 local time |
| Recovery | Any batch replayable from `Files/landing` (bronze is append-only, silver/gold are MERGE) |
| Data quality | Pipeline fails closed above 2% quarantine rate; every quarantined row has a reason code |
| Scale | Designed for full NYC volume (about 3M trips per month); see performance notes in TechnicalDesign.md |
| Cost | Single F-SKU capacity; notebooks use starter pools; OPTIMIZE only on changed tables |
