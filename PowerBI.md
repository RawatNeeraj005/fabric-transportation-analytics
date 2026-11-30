# Power BI Design - Enterprise Transportation Analytics Platform

Semantic model in TMDL (`src/semantic-model/definition/`), Direct Lake on the Warehouse `dw` schema.
The model and report were designed but not deployed or rendered (see `screenshots/README.md`).

## 1. Semantic model

| Item | Choice | Reason |
|---|---|---|
| Storage mode | Direct Lake (Warehouse `dw` tables) | Import-like speed without scheduled import refresh |
| Tables | Trips, Vehicle Shift (facts); Date, Hour, Zone, Driver, Vehicle, Vendor, Payment Type, Rate Code (dims); Security User Vendor (hidden) | Star schema, no snowflaking |
| Relationships | 11, all many-to-one, single direction; dropoff zone inactive | Predictable filter flow; role-playing zone via `USERELATIONSHIP` |
| Measures | 28, homed on `Trips` (Direct Lake cannot host an empty calculated measure table) | Display folders: Revenue, Profit (estimated), Volume, Driver, Vehicle, Demand, Data Quality, Time Intelligence |
| Fact columns | Hidden | Authors use measures only; `discourageImplicitMeasures` set |
| Date table | `Date[calendar_date]` marked as key | Time intelligence |

### Key DAX measures

```dax
Operator Revenue      = SUM ( Trips[operator_revenue] )
Revenue per Trip      = DIVIDE ( [Operator Revenue], [Trip Count] )
Estimated Profit      = SUM ( Trips[estimated_profit] )            -- assumption-driven cost
Est. Profit Margin %  = DIVIDE ( [Estimated Profit], [Operator Revenue] )

Active Drivers =
    CALCULATE ( DISTINCTCOUNT ( Trips[driver_key] ), KEEPFILTERS ( Trips[driver_key] <> -1 ) )
    -- -1 is the Unknown member, a real key (not BLANK), so DISTINCTCOUNTNOBLANK would not exclude it

Revenue per Engaged Hour = DIVIDE ( [Operator Revenue], [Engaged Hours] )

Vehicle Utilization % = DIVIDE ( [Engaged Shift Hours], [Shift Hours] )   -- ratio of sums

Avg Trips per Day =
    VAR FirstTrip = CALCULATE ( MIN ( Trips[pickup_ts] ), REMOVEFILTERS ( Hour ) )
    VAR LastTrip  = CALCULATE ( MAX ( Trips[pickup_ts] ), REMOVEFILTERS ( Hour ) )
    VAR DaysInRange = COUNTROWS ( FILTER ( VALUES ( 'Date'[calendar_date] ),
        'Date'[calendar_date] >= INT ( FirstTrip ) && 'Date'[calendar_date] <= INT ( LastTrip ) ) )
    RETURN DIVIDE ( [Trip Count], DaysInRange )

Dropoff Trip Count =
    CALCULATE ( [Trip Count], USERELATIONSHIP ( Trips[dropoff_location_key], Zone[location_key] ) )
```

Full list with format strings: `src/semantic-model/definition/tables/Trips.tmdl`.

### Row-level security

- Role **Vendor Scope** (`roles/Vendor Scope.tmdl`): `Vendor[vendor_key] IN` the vendors mapped to
  `USERPRINCIPALNAME()` in the hidden `Security User Vendor` table.
- `Vehicle Shift` is fleet-owned and not vendor-scoped in this design (documented in the role file).
- Test with "View as role" plus a before/after KPI grid per role (totals per vendor must sum to the
  unrestricted total).
- Warehouse SQL RLS exists for SQL users; the model connects with a fixed identity so Direct Lake is not
  forced to DirectQuery.

### Performance practices

- No calculated columns or calculated tables (Direct Lake friendly).
- High-cardinality columns (`trip_id`, timestamps) hidden; visuals group by Date/Hour/Zone keys.
- Ratio KPIs computed as ratio of sums.
- Peak-demand heatmap uses the `Hour` dimension (24 rows), not the timestamp.
- Validate with Performance Analyzer and DAX Studio server timings after deployment (target: every visual
  under 1 s on F64 at full volume - a design target, not measured).

## 2. Report design (page by page)

Global: page-level slicers for Date range, Borough, Vendor; consistent card row on top; data freshness
(latest OK timestamp in `etl.load_log`) in the footer of every page.

### Page 1 - Executive Overview

```
+---------------------------------------------------------------------------------+
| Date range [.......]   Borough [All v]   Vendor [All v]          Last load: ... |
+-----------+-----------+-----------+-----------+-----------+---------------------+
| Trips     | Operator  | Revenue / | Est.      | Est.      | Telematics          |
|           | Revenue   | Trip      | Profit    | Margin %  | Coverage %          |
+-----------+-----------+-----------+-----------+-----------+---------------------+
| Operator Revenue and Est. Profit by day (line + column, MoM % tooltip)          |
|                                                                                 |
+---------------------------------------+-----------------------------------------+
| Revenue by Borough (bar)              | Revenue mix: fare / extra / tip (100% ) |
+---------------------------------------+-----------------------------------------+
```
Question answered: are we growing and profitable? Profit visuals carry an "estimated - assumption-driven" subtitle.

### Page 2 - Driver Performance

```
+-----------+---------------------+-----------------+---------------------------+
| Active    | Revenue per         | Trips per       | Card Tip Rate %           |
| Drivers   | Engaged Hour        | Driver per Day  |                           |
+-----------+---------------------+-----------------+---------------------------+
| Driver table: driver_id | Trips | Revenue | Rev/Engaged Hr | Tip % | Rank      |
| (conditional formatting on Rev/Engaged Hr, Unknown driver excluded)            |
+---------------------------------------+---------------------------------------+
| Scatter: Engaged Hours (x) vs         | Distribution of Rev/Engaged Hr        |
| Revenue (y), size = trips             | (histogram by band)                   |
+---------------------------------------+---------------------------------------+
```
Drill-through to a driver detail page (daily trend, zones served).

### Page 3 - Fleet Utilization

```
+-----------------+-------------------+------------------+----------------------+
| Active Vehicles | Vehicle Util. %   | Shift Hours      | Engaged Shift Hours  |
+-----------------+-------------------+------------------+----------------------+
| Matrix: vehicle_id x calendar_date, value = Vehicle Utilization % (heat colors) |
+---------------------------------------+---------------------------------------+
| Bottom 10 vehicles by utilization     | Utilization trend (line, 7-day avg)   |
+---------------------------------------+---------------------------------------+
```

### Page 4 - Demand and Peak Hours

```
+-----------------+-----------------+------------------+------------------------+
| Avg Trips/Day   | Peak Hour       | Peak Hour Share  | Avg Trip Duration      |
+-----------------+-----------------+------------------+------------------------+
| Heatmap matrix: day_name (rows, Mon..Sun) x hour_of_day (0..23), Avg Trips/Day |
|                                                                               |
+---------------------------------------+---------------------------------------+
| Pickup vs Dropoff trips by zone       | Trips by day_part (bar)               |
| (Trip Count vs Dropoff Trip Count)    |                                       |
+---------------------------------------+---------------------------------------+
```

### Page 5 - Data Quality (operations audience)

```
+-----------------+-----------------+------------------+------------------------+
| Quarantined     | Quarantine %    | Telematics       | Last successful load   |
| rows (period)   | (last batch)    | Coverage %       |                        |
+-----------------+-----------------+------------------+------------------------+
| Quarantine by rule code (bar)         | DQ check results history (table)      |
+---------------------------------------+---------------------------------------+
```
Fed by a small separate model on `silver_trips_quarantine`, `etl_run_log`, `dq_check_results` (lakehouse
SQL endpoint), restricted to the data team.

## 3. Accessibility and standards

- Colour-blind-safe palette; no meaning conveyed by colour alone (icons/labels on variance).
- Alt text on every visual; logical tab order; minimum 12 pt text.
- Number formats: currency 2 dp on cards, 0 dp on axes; percentages 1 dp.
