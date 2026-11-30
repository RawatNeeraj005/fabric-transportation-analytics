# Screenshots

No screenshots are included yet: Power BI and Fabric cannot be rendered from this repository. After
deploying (see README > Implementation Guide), capture the images below and save them here with these
exact file names. Wireframes for every report page are in [../PowerBI.md](../PowerBI.md).

| # | File name | What to capture |
|---|---|---|
| 1 | `01_workspace_items.png` | Fabric workspace list showing lh_transport, wh_transport, notebooks, pipeline, semantic model, report |
| 2 | `02_pipeline_run.png` | `pl_transport_daily` successful run (activity Gantt view) |
| 3 | `03_lakehouse_tables.png` | Lakehouse explorer with bronze_, silver_, gold_ tables |
| 4 | `04_quarantine_sample.png` | `silver_trips_quarantine` query grouped by `dq_reasons` (no raw payload visible) |
| 5 | `05_warehouse_rpt_views.png` | Warehouse explorer with `rpt` views and a `vw_kpi_daily` result |
| 6 | `06_model_diagram.png` | Semantic model diagram view (star schema, inactive dropoff relationship dashed) |
| 7 | `07_page_executive.png` | Report page 1 - Executive Overview |
| 8 | `08_page_driver.png` | Report page 2 - Driver Performance |
| 9 | `09_page_fleet.png` | Report page 3 - Fleet Utilization |
| 10 | `10_page_demand.png` | Report page 4 - Demand and Peak Hours heatmap |
| 11 | `11_page_dq.png` | Report page 5 - Data Quality |
| 12 | `12_rls_view_as.png` | "View as role: Vendor Scope" showing filtered totals |
| 13 | `13_validate_run.png` | Terminal output of `python tests/validate.py` (35/35 passed) |

Guidelines: 1600 px wide minimum, synthetic or public data only, no tenant names, user names or
workspace IDs visible.

## Wireframe - Executive Overview

```
+---------------------------------------------------------------------------------+
| Date range [.......]   Borough [All v]   Vendor [All v]          Last load: ... |
+-----------+-----------+-----------+-----------+-----------+---------------------+
| Trips     | Operator  | Revenue / | Est.      | Est.      | Telematics          |
|           | Revenue   | Trip      | Profit    | Margin %  | Coverage %          |
+-----------+-----------+-----------+-----------+-----------+---------------------+
| Operator Revenue and Est. Profit by day (line + column)                         |
+---------------------------------------+-----------------------------------------+
| Revenue by Borough (bar)              | Revenue mix: fare / extra / tip         |
+---------------------------------------+-----------------------------------------+
```

## Wireframe - Demand and Peak Hours

```
+-----------------+-----------------+------------------+------------------------+
| Avg Trips/Day   | Peak Hour       | Peak Hour Share  | Avg Trip Duration      |
+-----------------+-----------------+------------------+------------------------+
|        00 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20 21 22 23 |
| Mon    .  .  .  .  .  .  o  O  #  O  o  o  o  o  o  o  O  #  #  O  o  o  .  .  |
| ...                                                                           |
| Sun    o  .  .  .  .  .  .  o  o  o  o  o  o  o  o  o  o  O  O  o  o  o  .  .  |
|   legend: . low   o medium   O high   # peak  (value = Avg Trips per Day)     |
+-------------------------------------------------------------------------------+
```
