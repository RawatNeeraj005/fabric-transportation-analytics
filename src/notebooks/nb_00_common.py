# Fabric notebook source
# Notebook: nb_00_common        Lakehouse: lh_transport (default)
# Shared helpers, loaded by the other notebooks with:  %run nb_00_common
# NOTE: reference implementation - not executed against a Fabric workspace.
# The SQL these helpers run IS executed locally by tests/validate.py (DuckDB).

# COMMAND ----------

import re
import json
from datetime import datetime, timezone
from pyspark.sql import SparkSession, functions as F

spark = SparkSession.builder.getOrCreate()

SQL_ROOT = "/lakehouse/default/Files/sql/lakehouse"   # deployed from repo src/sql/lakehouse by CI
WATERMARK_TABLE = "etl_watermark"
RUN_LOG_TABLE = "etl_run_log"
EPOCH = "1900-01-01 00:00:00"

# COMMAND ----------

spark.sql(f"""
CREATE TABLE IF NOT EXISTS {WATERMARK_TABLE} (
    process_name STRING, watermark_ts TIMESTAMP, updated_at TIMESTAMP, run_id STRING
) USING DELTA""")

spark.sql(f"""
CREATE TABLE IF NOT EXISTS {RUN_LOG_TABLE} (
    run_id STRING, notebook STRING, step STRING, status STRING, rows_affected BIGINT,
    message STRING, logged_at TIMESTAMP
) USING DELTA""")

# COMMAND ----------

def split_statements(sql_text: str) -> list:
    """A statement ends with ';' at the end of a line (same rule as tests/validate.py),
    so ';' inside string literals such as concat_ws(';', ...) is safe."""
    parts = re.split(r";\s*$", sql_text, flags=re.MULTILINE)
    out = []
    for p in parts:
        code = "\n".join(l for l in p.splitlines() if not l.strip().startswith("--")).strip()
        if code:
            out.append(p.strip())
    return out


def run_sql_file(file_name: str, params: dict | None = None, run_id: str = "adhoc") -> None:
    """Run every statement in a versioned SQL file, substituting named parameters."""
    with open(f"{SQL_ROOT}/{file_name}") as fh:
        text = fh.read()
    for k, v in (params or {}).items():
        text = text.replace("${" + k + "}", str(v))
    for i, stmt in enumerate(split_statements(text), start=1):
        spark.sql(stmt)
        log_step(run_id, file_name, f"stmt_{i}", "OK")


def get_watermark(process_name: str) -> str:
    row = (spark.table(WATERMARK_TABLE)
           .where(F.col("process_name") == process_name)
           .agg(F.max("watermark_ts").alias("wm")).collect()[0])
    return row["wm"].strftime("%Y-%m-%d %H:%M:%S") if row["wm"] else EPOCH


def set_watermark(process_name: str, new_ts: str, run_id: str) -> None:
    """Idempotent upsert; only ever moves the watermark forward."""
    spark.sql(f"""
        MERGE INTO {WATERMARK_TABLE} t
        USING (SELECT '{process_name}' AS process_name, CAST('{new_ts}' AS TIMESTAMP) AS watermark_ts,
                      current_timestamp AS updated_at, '{run_id}' AS run_id) s
        ON t.process_name = s.process_name
        WHEN MATCHED AND s.watermark_ts > t.watermark_ts THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *""")


def log_step(run_id: str, notebook: str, step: str, status: str, rows: int = 0, message: str = "") -> None:
    (spark.createDataFrame(
        [(run_id, notebook, step, status, rows, message[:4000], datetime.now(timezone.utc))],
        "run_id string, notebook string, step string, status string, rows_affected long, message string, logged_at timestamp")
     .write.mode("append").saveAsTable(RUN_LOG_TABLE))
