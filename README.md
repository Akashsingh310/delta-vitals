# delta-vitals

Find Delta tables on Databricks that need attention: too many small files, partitioning that
doesn't pay off, expensive MERGEs, or unexpected growth.

delta-vitals runs from a notebook or the command line. It only reads table metadata and never
changes your tables. Each finding comes with the numbers behind it.

> **Beta.** So far it has been tested only with mocked Spark and SQL clients, not against a live
> workspace. See [compatibility](docs/compatibility.md).

## Try it without Databricks

From a clone of this repository:

```bash
pip install -e .
python examples/demo_offline.py
```

This scans made-up tables and writes an HTML and a JSON report. There is also a
[sample report](docs/sample/demo-report.html) in the repo.

## Use it in a notebook

The package isn't on PyPI yet, so build the wheel and upload it to a volume:

```bash
pip install build
python -m build --wheel
```

```python
%pip install /Volumes/<catalog>/<schema>/<volume>/delta_vitals-0.5.1-py3-none-any.whl
dbutils.library.restartPython()
```

Check a single table:

```python
from delta_vitals import diagnose

diagnose("main.sales.orders")
```

Or scan a schema and save the report:

```python
from delta_vitals import HealthChecker

report = HealthChecker(spark=spark).scan("main.sales")
report.show()
displayHTML(report.to_html())
report.to_json("/tmp/delta-vitals-report.json")
```

## Use it from the command line

The CLI connects through a SQL warehouse:

```bash
pip install ".[sql]"

export DATABRICKS_SERVER_HOSTNAME=...
export DATABRICKS_HTTP_PATH=...
export DATABRICKS_CLIENT_ID=...
export DATABRICKS_CLIENT_SECRET=...

delta-vitals scan --schema main.sales --format html --output report.html
delta-vitals scan --table main.sales.orders --history snapshots.json --fail-on attention
```

Exit codes: `0` success, `1` the scan failed or a table could not be read, `2` a table reached
the `--fail-on` level.

## AI explanations (optional)

`diagnose("main.sales.orders", ai=True)` asks Databricks `ai_gen()` to explain the findings. Pass
`endpoint="name"` to use your own serving endpoint. Only metrics and findings are sent, without
row data or table and column names. Model charges may apply.

## How it works

![Architecture](docs/images/architecture.png)

## Documentation

- [Health checks and thresholds](docs/checks.md)
- [Authentication](docs/auth.md) and [permissions](docs/permissions.md)
- [Security and privacy](docs/security.md)
- [Architecture](docs/architecture.md)
- [Compatibility](docs/compatibility.md)
- [Troubleshooting](docs/troubleshooting.md)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Released under the [MIT License](LICENSE).
