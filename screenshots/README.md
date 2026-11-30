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

## Dashboard mockups (rendered design mockups, not screenshots)

These PNGs are design mockups, not Power BI screenshots. They follow the page layouts in the dashboard design doc and every number on them is computed from the synthetic sample by `screenshots/mockups/generate_mockups.py`, which runs the lakehouse SQL in `src/sql/lakehouse/` and the KPI views in `tests/sql/kpi_views_duckdb.sql`, run in DuckDB with the `tests/validate.py` harness (first batch only). The canvas is deliberately neutral (no product UI, logos or fonts) and each image carries a "Design mockup - synthetic sample data" footer. Charts follow a shared standard: one value axis per chart, so dual-axis visuals in the design doc are drawn as stacked single-axis panels, and pie tiles as segmented bars. The real screenshots listed above are still to be captured; the mockups do not replace them.

```bash
pip install -r requirements.txt matplotlib
python screenshots/mockups/generate_mockups.py   # writes screenshots/mockups/*.png (3200 x 1800, 16:9)
```

**Page 1 - Executive Overview**

![Page 1 - Executive Overview - design mockup](mockups/pbi_mock_01_executive_overview.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

**Page 2 - Driver Performance**

![Page 2 - Driver Performance - design mockup](mockups/pbi_mock_02_driver_performance.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

**Page 3 - Fleet Utilization**

![Page 3 - Fleet Utilization - design mockup](mockups/pbi_mock_03_fleet_utilization.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

**Page 4 - Demand and Peak Hours heatmap**

![Page 4 - Demand and Peak Hours heatmap - design mockup](mockups/pbi_mock_04_demand_peak_hours.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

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
