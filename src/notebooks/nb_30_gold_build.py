# Fabric notebook source
# Notebook: nb_30_gold_build   Lakehouse: lh_transport (default)
# Silver -> Gold: conformed dimensions (stable surrogate keys), trip fact MERGE,
# vehicle-shift utilization fact and demand / driver aggregates.
# NOTE: reference implementation - not executed against a Fabric workspace.

# COMMAND ----------

run_id = "manual"

# COMMAND ----------

# MAGIC %run nb_00_common

# COMMAND ----------

from pyspark.sql import functions as F

wm = get_watermark("gold")
new_high = spark.table("silver_trips").agg(F.max("_silver_loaded_at")).collect()[0][0]
params = {"watermark_ts": wm}

run_sql_file("20_gold_dimensions.sql", params, run_id)
run_sql_file("21_gold_fact_trip.sql", params, run_id)
run_sql_file("22_gold_aggregates.sql", params, run_id)

if new_high is not None:
    set_watermark("gold", new_high.strftime("%Y-%m-%d %H:%M:%S"), run_id)

# COMMAND ----------

# Direct Lake friendliness: V-Order is on by default in Fabric; compact small files
for t in ["gold_fact_trip", "gold_fact_vehicle_shift", "gold_agg_hourly_demand", "gold_agg_driver_daily"]:
    spark.sql(f"OPTIMIZE {t}")
spark.sql("OPTIMIZE gold_fact_trip ZORDER BY (pickup_date_key)")

log_step(run_id, "nb_30_gold_build", "complete", "OK",
         spark.table("gold_fact_trip").count(), f"gold watermark {wm} -> {new_high}")
