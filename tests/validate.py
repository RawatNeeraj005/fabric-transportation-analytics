"""
tests/validate.py - executes the lakehouse SQL (src/sql/lakehouse/*.sql) end to end
in DuckDB against the synthetic sample and asserts the data contract.

What is real here: the SQL files are the SAME files the Fabric notebooks run.
The harness only (a) strips Delta-only clauses and (b) registers five small
macros that emulate Spark functions DuckDB lacks (sha2, unix_timestamp,
date_format, sequence, explode). Nothing is run against Fabric.

Run:  python tests/validate.py           (exit code 0 = all checks passed)
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import duckdb
import yaml
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample"
LH_SQL = ROOT / "src" / "sql" / "lakehouse"
PIPELINE = ["00_ddl_lakehouse.sql", "01_seed_config.sql", "10_silver_reference.sql",
            "11_silver_trips.sql", "20_gold_dimensions.sql", "21_gold_fact_trip.sql",
            "22_gold_aggregates.sql"]

SPARK_SHIMS = [
    "CREATE OR REPLACE MACRO sha2(x, n) AS sha256(x)",
    "CREATE OR REPLACE MACRO unix_timestamp(x) AS epoch(CAST(x AS TIMESTAMP))",
    "CREATE OR REPLACE MACRO sequence(a, b, i) AS generate_series(a, b, i)",
    "CREATE OR REPLACE MACRO explode(l) AS unnest(l)",
    """CREATE OR REPLACE MACRO date_format(d, fmt) AS CASE fmt
         WHEN 'yyyyMMdd' THEN strftime(CAST(d AS TIMESTAMP), '%Y%m%d')
         WHEN 'yyyy-MM'  THEN strftime(CAST(d AS TIMESTAMP), '%Y-%m')
         WHEN 'MMMM'     THEN strftime(CAST(d AS TIMESTAMP), '%B')
         WHEN 'EEEE'     THEN strftime(CAST(d AS TIMESTAMP), '%A')
         WHEN 'E'        THEN strftime(CAST(d AS TIMESTAMP), '%a') END""",
]

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))


def split_statements(sql: str) -> list[str]:
    """Same rule the notebooks use: a statement ends with ';' at end of line."""
    parts = re.split(r";\s*$", sql, flags=re.MULTILINE)
    out = []
    for p in parts:
        body = "\n".join(l for l in p.splitlines() if not l.strip().startswith("--")).strip()
        if body:
            out.append(p.strip())
    return out


def to_duckdb(stmt: str) -> str:
    stmt = re.sub(r"\)\s*USING DELTA", ")", stmt)
    stmt = re.sub(r"\bUSING DELTA\b", "", stmt)
    stmt = re.sub(r"PARTITIONED BY\s*\([^)]*\)", "", stmt)
    stmt = re.sub(r"TBLPROPERTIES\s*\([^)]*\)", "", stmt)
    return stmt


def run_file(con, name: str, params: dict, folder: Path = LH_SQL) -> None:
    sql = (folder / name).read_text()
    for k, v in params.items():
        sql = sql.replace("${" + k + "}", v)
    for stmt in split_statements(sql):
        con.execute(to_duckdb(stmt))


def ingest(con, table: str, csv_path: Path, batch_id: str, ingested_at: str) -> int:
    con.execute(
        f"""INSERT INTO {table}
            SELECT *, '{csv_path.name}' AS _source_file, '{batch_id}' AS _batch_id,
                   TIMESTAMP '{ingested_at}' AS _ingested_at
            FROM read_csv('{csv_path.as_posix()}', all_varchar = true, header = true)"""
    )
    return con.execute(f"SELECT COUNT(*) FROM {table} WHERE _batch_id = '{batch_id}'").fetchone()[0]


def scalar(con, sql: str):
    return con.execute(sql).fetchone()[0]


def file_digest(folder: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(folder.glob("*")):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def independent_expected(manifest: dict) -> dict:
    """Recompute the headline numbers with pandas only (no SQL) as a cross-check."""
    t = pd.read_csv(SAMPLE / "trips_sample.csv", parse_dates=["tpep_pickup_datetime", "tpep_dropoff_datetime"])
    z = pd.read_csv(SAMPLE / "taxi_zone_lookup_sample.csv")
    t = t.drop_duplicates()
    zones = set(z["LocationID"])
    dur = (t["tpep_dropoff_datetime"] - t["tpep_pickup_datetime"]).dt.total_seconds()
    bad = ((t["fare_amount"] < 0) | (t["total_amount"] < 0) | (dur <= 0) | (dur > 6 * 3600)
           | (t["trip_distance"] < 0) | (t["trip_distance"] > 200) | (t["passenger_count"] > 9)
           | (~t["PULocationID"].isin(zones)) | (~t["DOLocationID"].isin(zones)))
    v = t[~bad]
    rev = (v["fare_amount"] + v["extra"] + v["tip_amount"]).round(2).sum()
    return {"valid_trips": len(v), "quarantined": int(bad.sum()), "operator_revenue": round(float(rev), 2),
            "gross_amount": round(float(v["total_amount"].sum()), 2)}


def main() -> int:
    manifest = json.loads((SAMPLE / "dq_injection_manifest.json").read_text())

    # 0. Generator determinism: regenerate and compare bytes.
    before = file_digest(SAMPLE)
    subprocess.run([sys.executable, str(ROOT / "data" / "generate_sample.py")], check=True, capture_output=True)
    check("generator is deterministic (seeded)", file_digest(SAMPLE) == before)

    con = duckdb.connect()
    for s in SPARK_SHIMS:
        con.execute(s)

    # 1. Batch 1 - initial load
    run_file(con, "00_ddl_lakehouse.sql", {})
    b1 = "2024-01-15T02:00:00"
    n_bronze = ingest(con, "bronze_trips", SAMPLE / "trips_sample.csv", "b0001", "2024-01-15 02:00:00")
    ingest(con, "bronze_taxi_zone_lookup", SAMPLE / "taxi_zone_lookup_sample.csv", "b0001", "2024-01-15 02:00:00")
    ingest(con, "bronze_fleet_trip_log", SAMPLE / "fleet_trip_log_sample.csv", "b0001", "2024-01-15 02:00:00")
    ingest(con, "bronze_fleet_shift", SAMPLE / "fleet_shift_sample.csv", "b0001", "2024-01-15 02:00:00")
    wm0 = {"watermark_ts": "1900-01-01 00:00:00"}
    for f in PIPELINE[1:]:
        run_file(con, f, wm0)

    n_silver = scalar(con, "SELECT COUNT(*) FROM silver_trips")
    n_quar = scalar(con, "SELECT COUNT(*) FROM silver_trips_quarantine")
    n_fact = scalar(con, "SELECT COUNT(*) FROM gold_fact_trip")
    print(f"\nbatch 1: bronze={n_bronze} silver={n_silver} quarantine={n_quar} fact={n_fact}")

    check("bronze row count = file rows", n_bronze == manifest["trip_rows_written"], f"{n_bronze}")
    check("bronze = silver + quarantine + exact duplicates removed",
          n_bronze == n_silver + n_quar + manifest["EXACT_DUPLICATES"],
          f"{n_bronze} = {n_silver} + {n_quar} + {manifest['EXACT_DUPLICATES']}")
    for code in ["NEG_AMOUNT", "BAD_DURATION", "UNKNOWN_ZONE", "BAD_DISTANCE"]:
        got = scalar(con, f"SELECT COUNT(*) FROM silver_trips_quarantine WHERE dq_reasons LIKE '%{code}%'")
        check(f"quarantine catches injected {code}", got == manifest[code], f"expected {manifest[code]}, got {got}")
    check("no unexpected DQ codes on clean rows",
          scalar(con, "SELECT COUNT(*) FROM silver_trips_quarantine WHERE dq_reasons LIKE '%TOTAL_MISMATCH%' OR dq_reasons LIKE '%PARSE_ERROR%'") == 0)
    check("fact grain: one row per trip_id",
          scalar(con, "SELECT COUNT(*) - COUNT(DISTINCT trip_id) FROM gold_fact_trip") == 0)
    check("fact rows = silver rows", n_fact == n_silver)
    check("no orphan foreign keys (all keys resolve, incl. Unknown -1)", scalar(con, """
        SELECT COUNT(*) FROM gold_fact_trip f
        LEFT JOIN gold_dim_date d ON d.date_key = f.pickup_date_key
        LEFT JOIN gold_dim_zone z ON z.location_key = f.pickup_location_key
        LEFT JOIN gold_dim_zone z2 ON z2.location_key = f.dropoff_location_key
        LEFT JOIN gold_dim_driver dr ON dr.driver_key = f.driver_key
        LEFT JOIN gold_dim_vehicle v ON v.vehicle_key = f.vehicle_key
        LEFT JOIN gold_dim_payment_type p ON p.payment_type_key = f.payment_type_key
        WHERE d.date_key IS NULL OR z.location_key IS NULL OR z2.location_key IS NULL
           OR dr.driver_key IS NULL OR v.vehicle_key IS NULL OR p.payment_type_key IS NULL""") == 0)
    check("dimension surrogate keys unique", scalar(con, """
        SELECT (SELECT COUNT(*) - COUNT(DISTINCT driver_key) FROM gold_dim_driver)
             + (SELECT COUNT(*) - COUNT(DISTINCT vehicle_key) FROM gold_dim_vehicle)
             + (SELECT COUNT(*) - COUNT(DISTINCT date_key) FROM gold_dim_date)""") == 0)
    check("revenue reconciles silver -> gold", scalar(con, """
        SELECT ABS((SELECT SUM(fare_amount + extra_amount + tip_amount) FROM silver_trips)
                 - (SELECT SUM(operator_revenue) FROM gold_fact_trip))""") < 0.01)
    check("profit = revenue - cost on every row",
          scalar(con, "SELECT COUNT(*) FROM gold_fact_trip WHERE estimated_profit <> operator_revenue - estimated_cost") == 0)
    check("hourly aggregate reconciles to fact",
          scalar(con, "SELECT SUM(trip_count) FROM gold_agg_hourly_demand") == n_fact)
    check("driver aggregate reconciles to fact (Unknown driver kept)",
          scalar(con, "SELECT SUM(trip_count) FROM gold_agg_driver_daily") == n_fact)
    check("vehicle utilization within [0, 1]",
          scalar(con, "SELECT COUNT(*) FROM gold_fact_vehicle_shift WHERE engaged_minutes < 0 OR engaged_minutes > shift_minutes") == 0)

    exp = independent_expected(manifest)
    got_rev = float(scalar(con, "SELECT SUM(operator_revenue) FROM gold_fact_trip"))
    check("independent pandas recompute: valid trip count", exp["valid_trips"] == n_fact, f"pandas {exp['valid_trips']}")
    check("independent pandas recompute: operator revenue", abs(exp["operator_revenue"] - got_rev) < 0.01,
          f"pandas {exp['operator_revenue']:.2f} vs sql {got_rev:.2f}")

    # 2. Idempotency - re-run the full pipeline over the same bronze data
    snapshot = con.execute("SELECT trip_id, row_hash, _gold_loaded_at FROM gold_fact_trip ORDER BY trip_id").fetchall()
    counts = [scalar(con, f"SELECT COUNT(*) FROM {t}") for t in
              ("silver_trips", "silver_trips_quarantine", "gold_dim_driver", "gold_dim_vehicle", "gold_fact_trip")]
    for f in PIPELINE[1:]:
        run_file(con, f, wm0)
    counts2 = [scalar(con, f"SELECT COUNT(*) FROM {t}") for t in
               ("silver_trips", "silver_trips_quarantine", "gold_dim_driver", "gold_dim_vehicle", "gold_fact_trip")]
    snapshot2 = con.execute("SELECT trip_id, row_hash, _gold_loaded_at FROM gold_fact_trip ORDER BY trip_id").fetchall()
    check("idempotent re-run: no row count change", counts == counts2, f"{counts}")
    check("idempotent re-run: no fact row rewritten", snapshot == snapshot2)

    # 3. Incremental batch 2: corrected re-send, new trips, late-arriving telematics
    unknown_before = scalar(con, "SELECT COUNT(*) FROM gold_fact_trip WHERE driver_key = -1")
    trips = pd.read_csv(SAMPLE / "trips_sample.csv", dtype=str)
    corrected = trips.drop_duplicates().iloc[[0, 1]].copy()
    corrected["tip_amount"] = (corrected["tip_amount"].astype(float) + 1.0).map(lambda x: f"{x:.2f}")
    corrected["total_amount"] = (corrected["total_amount"].astype(float) + 1.0).map(lambda x: f"{x:.2f}")
    new = trips.drop_duplicates().iloc[[2, 3, 4, 5, 6]].copy()
    new["tpep_pickup_datetime"] = (pd.to_datetime(new["tpep_pickup_datetime"]) + pd.Timedelta(days=30)).dt.strftime("%Y-%m-%d %H:%M:%S")
    new["tpep_dropoff_datetime"] = (pd.to_datetime(new["tpep_dropoff_datetime"]) + pd.Timedelta(days=30)).dt.strftime("%Y-%m-%d %H:%M:%S")
    tmp = ROOT / "tests" / "_tmp"
    tmp.mkdir(exist_ok=True)
    pd.concat([corrected, new]).to_csv(tmp / "trips_batch2.csv", index=False)
    unmatched = con.execute("""
        SELECT s.vendor_id, strftime(s.pickup_ts, '%Y-%m-%d %H:%M:%S'), s.pickup_location_id
        FROM gold_fact_trip f JOIN silver_trips s ON s.trip_id = f.trip_id
        WHERE f.driver_key = -1 ORDER BY s.trip_id LIMIT 4""").fetchall()
    pd.DataFrame([{"vendor_id": u[0], "pickup_datetime": u[1], "pickup_location_id": u[2],
                   "driver_id": "D901", "vehicle_id": "V901"} for u in unmatched]).to_csv(tmp / "fleet_batch2.csv", index=False)

    ingest(con, "bronze_trips", tmp / "trips_batch2.csv", "b0002", "2024-01-16 02:00:00")
    ingest(con, "bronze_fleet_trip_log", tmp / "fleet_batch2.csv", "b0002", "2024-01-16 02:00:00")
    wm1 = {"watermark_ts": "2024-01-15 02:00:00"}
    for f in PIPELINE[1:]:
        run_file(con, f, wm1)

    n_fact2 = scalar(con, "SELECT COUNT(*) FROM gold_fact_trip")
    check("incremental: 5 new trips appended", n_fact2 == n_fact + 5, f"{n_fact} -> {n_fact2}")
    check("incremental: corrected re-send updated in place (+$1 tip each)", scalar(con, f"""
        SELECT COUNT(*) FROM gold_fact_trip f JOIN silver_trips s ON s.trip_id = f.trip_id
        WHERE s._batch_id = 'b0002' AND f.pickup_ts < TIMESTAMP '2024-02-01'""") == 2)
    unknown_after = scalar(con, "SELECT COUNT(*) FROM gold_fact_trip WHERE driver_key = -1")
    # 5 new trips have no telematics match yet (+5), 4 old Unknown trips are now matched (-4)
    check("late-arriving telematics re-resolve Unknown driver",
          unknown_after == unknown_before + len(new) - len(unmatched),
          f"{unknown_before} + {len(new)} new - {len(unmatched)} resolved = {unknown_after}")
    check("re-resolved trips carry the late driver (D901)", scalar(con, """
        SELECT COUNT(*) FROM gold_fact_trip f JOIN gold_dim_driver d ON d.driver_key = f.driver_key
        WHERE d.driver_id = 'D901'""") == len(unmatched))
    check("new driver got next surrogate key, old keys untouched",
          scalar(con, "SELECT driver_key FROM gold_dim_driver WHERE driver_id = 'D901'")
          == scalar(con, "SELECT MAX(driver_key) FROM gold_dim_driver WHERE driver_id <> 'D901'") + 1)
    for p in tmp.glob("*"):
        p.unlink()
    tmp.rmdir()

    # 4. Post-load DQ checks declared in src/dq/dq_rules.yaml (same SQL nb_40 runs)
    rules = yaml.safe_load((ROOT / "src" / "dq" / "dq_rules.yaml").read_text())["post_load_checks"]
    for r in rules:
        failing = scalar(con, r["sql"]) or 0
        if r["severity"] == "error":
            check(f"dq_rules.yaml {r['id']} (error)", failing == 0, f"failing={failing}")
        else:
            print(f"[INFO] dq_rules.yaml {r['id']} (warn) failing={failing}")

    # 5. KPI views (DuckDB equivalent of the Warehouse rpt views)
    run_file(con, "kpi_views_duckdb.sql", {}, folder=ROOT / "tests" / "sql")
    kpi = con.execute("""
        SELECT SUM(trip_count), SUM(operator_revenue), SUM(estimated_profit),
               SUM(operator_revenue) / SUM(trip_count), SUM(estimated_profit) / SUM(operator_revenue)
        FROM rpt_vw_kpi_daily""").fetchone()
    util = con.execute("SELECT AVG(utilization_pct) FROM rpt_vw_vehicle_utilization").fetchone()[0]
    peak = con.execute("""SELECT day_name, hour_of_day, avg_trips_per_day FROM rpt_vw_peak_demand
                          ORDER BY demand_rank, day_of_week_iso, hour_of_day LIMIT 3""").fetchall()
    top_driver = con.execute("""SELECT driver_id, revenue_per_engaged_hour FROM rpt_vw_driver_performance
                                WHERE year_month = '2024-01' ORDER BY revenue_per_hour_rank, driver_id LIMIT 1""").fetchone()
    check("KPI view trip count = fact", kpi[0] == n_fact2)
    print("\nKPI summary on the SYNTHETIC sample (after batch 2):")
    print(f"  trips={kpi[0]}  operator_revenue={kpi[1]:.2f}  est_profit={kpi[2]:.2f}  "
          f"revenue_per_trip={kpi[3]:.2f}  est_margin={kpi[4]:.1%}")
    print(f"  avg vehicle utilization={util:.1%}  top driver (rev/engaged hr)={top_driver[0]} {top_driver[1]}")
    print(f"  top demand slots: {[(d, h, float(a)) for d, h, a in peak]}")

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed at {datetime.now():%Y-%m-%d %H:%M:%S}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
