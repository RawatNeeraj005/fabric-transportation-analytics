# Fabric notebook source
# Notebook: nb_20_silver_transform   Lakehouse: lh_transport (default)
# Bronze -> Silver: typing, de-duplication, DQ quarantine, idempotent MERGE.
# All transformation logic lives in versioned SQL files (src/sql/lakehouse/),
# which tests/validate.py executes locally against the synthetic sample.
# NOTE: reference implementation - not executed against a Fabric workspace.

# COMMAND ----------

run_id = "manual"
max_quarantine_pct = 2.0      # fail the run if more than this % of new trips are quarantined

# COMMAND ----------

# MAGIC %run nb_00_common

# COMMAND ----------

from pyspark.sql import functions as F

wm = get_watermark("silver")
new_high = (spark.table("bronze_trips").where(F.col("_ingested_at") > F.lit(wm).cast("timestamp"))
            .agg(F.max("_ingested_at")).collect()[0][0])
if new_high is None:
    log_step(run_id, "nb_20_silver_transform", "noop", "SKIPPED", 0, f"no bronze rows after {wm}")
    mssparkutils.notebook.exit("no new data")

params = {"watermark_ts": wm}
run_sql_file("01_seed_config.sql", run_id=run_id)
run_sql_file("10_silver_reference.sql", params, run_id)
run_sql_file("11_silver_trips.sql", params, run_id)

# COMMAND ----------

# DQ gate on this batch: the views from 11_silver_trips.sql are still in session
stats = spark.sql("""
    SELECT COUNT(*) AS candidates,
           SUM(CASE WHEN dq_reasons IS NOT NULL THEN 1 ELSE 0 END) AS quarantined
    FROM vw_trips_validated""").collect()[0]
pct = 100.0 * (stats["quarantined"] or 0) / max(stats["candidates"], 1)
log_step(run_id, "nb_20_silver_transform", "dq_gate", "OK" if pct <= max_quarantine_pct else "FAILED",
         stats["quarantined"] or 0, f"quarantine {pct:.2f}% of {stats['candidates']}")
if pct > max_quarantine_pct:
    # Watermark is NOT advanced: the batch is re-processed after the source is fixed.
    raise RuntimeError(f"Quarantine rate {pct:.2f}% exceeds threshold {max_quarantine_pct}%")

set_watermark("silver", new_high.strftime("%Y-%m-%d %H:%M:%S"), run_id)

# COMMAND ----------

spark.sql("OPTIMIZE silver_trips ZORDER BY (pickup_date, trip_id)")   # weekly in production; cheap on small deltas
