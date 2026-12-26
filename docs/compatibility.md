# Compatibility

- Python 3.9 or later
- PySpark 3.4 or later in notebooks, because the scan uses named parameters in `spark.sql`
- `databricks-sql-connector` 3.0 or later for the command line (installed with the `sql` extra)

Works with three-level names (`catalog.schema.table`), including `hive_metastore`. Views and
non-Delta tables are skipped.
