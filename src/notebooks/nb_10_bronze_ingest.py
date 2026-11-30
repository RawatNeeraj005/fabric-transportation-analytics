# Fabric notebook source
# Notebook: nb_10_bronze_ingest   Lakehouse: lh_transport (default)
# Lands one source file from Files/landing/<entity>/ into its bronze Delta table.
#   - every column read as STRING (schema-on-read; typing happens in silver)
#   - adds _source_file, _batch_id, _ingested_at
#   - idempotent: a file already ingested is skipped, so pipeline retries are safe
# NOTE: reference implementation - not executed against a Fabric workspace.

# COMMAND ----------

# Parameters (overridden by the Data Factory pipeline)
entity = "trips"                                   # trips | taxi_zone_lookup | fleet_trip_log | fleet_shift
source_path = "Files/landing/trips/2024/01/data.csv"
batch_id = "manual"
run_id = "manual"

# COMMAND ----------

# MAGIC %run nb_00_common

# COMMAND ----------

from pyspark.sql import functions as F
from pyspark.sql.types import StructType, StructField, StringType

ENTITIES = {
    "trips": ("bronze_trips", [
        "VendorID", "tpep_pickup_datetime", "tpep_dropoff_datetime", "passenger_count", "trip_distance",
        "RatecodeID", "store_and_fwd_flag", "PULocationID", "DOLocationID", "payment_type", "fare_amount",
        "extra", "mta_tax", "tip_amount", "tolls_amount", "improvement_surcharge", "total_amount",
        "congestion_surcharge"]),
    "taxi_zone_lookup": ("bronze_taxi_zone_lookup", ["LocationID", "Borough", "Zone", "service_zone"]),
    "fleet_trip_log": ("bronze_fleet_trip_log",
                       ["vendor_id", "pickup_datetime", "pickup_location_id", "driver_id", "vehicle_id"]),
    "fleet_shift": ("bronze_fleet_shift", ["vehicle_id", "shift_date", "shift_start", "shift_end"]),
}
target_table, columns = ENTITIES[entity]
file_name = source_path.split("/")[-1]

run_sql_file("00_ddl_lakehouse.sql", run_id=run_id)

# COMMAND ----------

already = (spark.table(target_table)
           .where((F.col("_source_file") == source_path))
           .limit(1).count())
if already:
    log_step(run_id, "nb_10_bronze_ingest", entity, "SKIPPED", 0, f"{source_path} already ingested")
    mssparkutils.notebook.exit(json.dumps({"status": "skipped", "rows": 0}))

# COMMAND ----------

schema = StructType([StructField(c, StringType(), True) for c in columns])
df = (spark.read
      .option("header", "true")
      .option("mode", "PERMISSIVE")              # malformed lines kept; silver decides
      .option("enforceSchema", "false")          # header must match the declared columns
      .schema(schema)
      .csv(source_path)
      .withColumn("_source_file", F.lit(source_path))
      .withColumn("_batch_id", F.lit(batch_id))
      .withColumn("_ingested_at", F.current_timestamp()))

# Schema drift guard: new/unknown columns in the header fail fast instead of shifting data
header = spark.read.option("header", "true").csv(source_path).columns
drift = sorted(set(header) - set(columns))
if drift:
    log_step(run_id, "nb_10_bronze_ingest", entity, "FAILED", 0, f"schema drift: {drift}")
    raise ValueError(f"Schema drift in {source_path}: unexpected columns {drift}")

rows = df.count()
df.write.mode("append").format("delta").saveAsTable(target_table)
log_step(run_id, "nb_10_bronze_ingest", entity, "OK", rows, source_path)
mssparkutils.notebook.exit(json.dumps({"status": "ok", "rows": rows}))
