# Compatibility matrix

| Environment | Status |
|---|---|
| Python 3.9 and 3.12, mocked clients | Unit tests passed |
| Python 3.10, 3.11 | In CI config, not yet run |
| Any Databricks Runtime (classic or serverless) | **Not tested** |
| SQL Warehouse with databricks-sql-connector | **Not tested** |
| Unity Catalog managed / external, hive_metastore | **Not tested** |
| Model serving AI provider | **Not tested** |

`spark.sql` with named parameters needs PySpark 3.4 or later.

## Before calling it production-ready
1. Run `DELTA_VITALS_IT_SCHEMA=cat.schema pytest tests/integration`.
2. Run a notebook scan on each runtime you support and record results here.
3. Verify the permissions matrix with a low-privilege principal.
4. Benchmark a schema with hundreds of tables.
5. Add SBOM generation and signed tags to the release process.
