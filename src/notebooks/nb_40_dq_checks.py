# Fabric notebook source
# Notebook: nb_40_dq_checks   Lakehouse: lh_transport (default)
# Post-load data-quality checks (reconciliation, referential integrity, freshness).
# Rules are declared in src/dq/dq_rules.yaml (deployed to Files/config/).
# Results land in dq_check_results; any failed 'error' rule fails the pipeline,
# 'warn' rules only notify. Same checks are asserted locally by tests/validate.py.
# NOTE: reference implementation - not executed against a Fabric workspace.

# COMMAND ----------

run_id = "manual"

# COMMAND ----------

# MAGIC %run nb_00_common

# COMMAND ----------

import yaml
from datetime import datetime, timezone

with open("/lakehouse/default/Files/config/dq_rules.yaml") as fh:
    rules = yaml.safe_load(fh)["post_load_checks"]

spark.sql("""
CREATE TABLE IF NOT EXISTS dq_check_results (
    run_id STRING, rule_id STRING, severity STRING, failing_rows BIGINT, passed BOOLEAN,
    checked_at TIMESTAMP
) USING DELTA""")

# COMMAND ----------

results = []
for r in rules:
    failing = spark.sql(r["sql"]).collect()[0][0] or 0      # every check SQL returns failing-row count
    results.append((run_id, r["id"], r["severity"], int(failing), failing == 0, datetime.now(timezone.utc)))

(spark.createDataFrame(results, "run_id string, rule_id string, severity string, failing_rows long, "
                                "passed boolean, checked_at timestamp")
 .write.mode("append").saveAsTable("dq_check_results"))

errors = [r for r in results if r[2] == "error" and not r[4]]
warns = [r for r in results if r[2] == "warn" and not r[4]]
log_step(run_id, "nb_40_dq_checks", "summary", "FAILED" if errors else "OK", len(errors),
         f"errors={[e[1] for e in errors]} warns={[w[1] for w in warns]}")
if errors:
    raise RuntimeError(f"DQ errors: {[(e[1], e[3]) for e in errors]}")
mssparkutils.notebook.exit(json.dumps({"warnings": [w[1] for w in warns]}))
