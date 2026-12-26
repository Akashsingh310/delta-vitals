# delta-vitals

Read-only health checks for Delta tables on Databricks, from a notebook or the command line.

It scans a table or a whole schema and reports:

- **Small files:** many files with a small average size
- **VACUUM:** replaced files that are past the retention period, or a retention under 7 days
- **OPTIMIZE:** when it last ran, and clustered tables that are overdue
- **Liquid clustering:** whether it is on, its columns, and large tables that could use it
- **Z-order:** the columns used and when it last ran
- **Partitioning:** partitioned tables that are smaller than Databricks recommends
- **Write patterns:** frequent small writes, and MERGEs that rewrite many unchanged rows
- **Growth:** unexpected size changes since your last scan (optional)

Each finding comes with the numbers behind it, and `diagnose()` suggests SQL for many of them.
delta-vitals never runs that SQL and never changes your tables.

> **Beta.** The automated tests use mocked Spark and SQL clients, not a live workspace. See
> [compatibility](docs/compatibility.md).

## Installation

The package isn't on PyPI yet, so install it from source:

```bash
git clone https://github.com/Akashsingh310/delta-vitals.git
cd delta-vitals
pip install ".[sql]"
```

For a Databricks notebook, build a wheel and upload it to a Unity Catalog volume:

```bash
pip install build
python -m build --wheel    # creates dist/delta_vitals-0.7.0-py3-none-any.whl
```

```python
%pip install /Volumes/<catalog>/<schema>/<volume>/delta_vitals-0.7.0-py3-none-any.whl
dbutils.library.restartPython()
```

## Quick start

### In a notebook

```python
from delta_vitals import diagnose

diagnose("main.sales.orders")    # one table
diagnose("main.sales")           # every table in a schema
```

To save or display a report:

```python
from delta_vitals import HealthChecker

report = HealthChecker(spark=spark).scan("main.sales")
displayHTML(report.to_html())
report.to_json("/tmp/delta-vitals-report.json")
```

### On the command line

The CLI connects through a SQL warehouse. See [authentication](docs/auth.md) for other options.

```bash
export DATABRICKS_SERVER_HOSTNAME=...
export DATABRICKS_HTTP_PATH=...
export DATABRICKS_CLIENT_ID=...
export DATABRICKS_CLIENT_SECRET=...

delta-vitals scan --table main.sales.orders
delta-vitals scan --schema main.sales --format html --output report.html
```

### Without Databricks

The demo scans made-up tables and writes an HTML and a JSON report:

```bash
python examples/demo_offline.py
```

## Example output

From `diagnose("main.sales.orders")` on the demo data, shortened:

```text
main.sales.orders [NEEDS_ATTENTION]
  Size: 6.0 GiB
  Files: 4,200
  Average file: 1.5 MiB
  Partitioned by: order_date
  Liquid clustering: No
  Z-order: Not found in the last 6 commits
  Last OPTIMIZE: Not found in the last 6 commits
  Last VACUUM: Not found in the last 6 commits
  [HIGH] Possible small-file accumulation (SMALL_FILE_SIGNAL, confidence: medium)
      4,200 files average 1.5 MiB. This can add file-management and query-planning
      overhead, depending on workload and layout.
  [WARNING] VACUUM recommended (VACUUM_RECOMMENDED, confidence: medium)
      1,500 replaced files (at least 3.0 GiB) are past the 7-day retention with no
      later VACUUM in the inspected history. They may still use storage.

Suggested SQL (not executed):
  OPTIMIZE `main`.`sales`.`orders`;

Suggested SQL (not executed):
  VACUUM `main`.`sales`.`orders` DRY RUN;
```

There is also a full [sample report](docs/sample/demo-report.html). Download it and open it in a
browser.

## Recommendations

| Finding | Severity | When it appears |
|---|---|---|
| Possible small-file accumulation | WARNING or HIGH | 10+ files averaging under 16 MiB |
| VACUUM recommended | WARNING | 100+ replaced files past retention, at least 20% of the current file count |
| VACUUM retention is under 7 days | WARNING | The table property is set below the default |
| Clustered table needs OPTIMIZE | WARNING | 24+ writes since the last OPTIMIZE |
| Partitioned below the guidance size | WARNING | Partitioned table under 1 TiB |
| Frequent small writes | WARNING | 24+ writes under 16 MiB in 24 hours |
| MERGE rewrites many unchanged rows | WARNING | 3+ MERGEs copying a median of 10+ rows per changed row |
| Consider liquid clustering | INFO | 100+ GiB with no partitioning or clustering |
| Deletion vectors are off | INFO | MERGE rewrites many rows and the feature is off |

These limits are starting points, not Databricks rules, apart from the partitioning and retention
guidance. [Health checks](docs/checks.md) lists every check and its likely false positives.

Each table also gets an overall status:

| Status | Meaning |
|---|---|
| `NEEDS_ATTENTION` | At least one HIGH finding |
| `REVIEW` | At least one WARNING |
| `PARTIAL` | Some evidence was missing, for example table history |
| `OK` | No HIGH or WARNING finding |
| `ERROR` | The table could not be read |

## Commands

### `delta-vitals scan`

```text
delta-vitals scan (--schema CATALOG.SCHEMA | --table CATALOG.SCHEMA.TABLE) [OPTIONS]

  --format text|json|html       Output format (default: text)
  --output FILE                 Write to a file (JSON unless --format is html)
  --config FILE                 JSON file with thresholds and limits
  --history FILE                Snapshot file for tracking growth between scans
  --max-tables N                Most tables to scan (default: 500)
  --fail-on review|attention    Exit with code 2 if a table reaches this status
```

| Exit code | Meaning |
|---|---|
| `0` | Success |
| `1` | The scan failed, or a table could not be read |
| `2` | A table reached the `--fail-on` level |

Use `--fail-on` to fail a scheduled job or CI pipeline when a table needs work.

### `diagnose()`

```python
diagnose(name, ai=False, endpoint="", config=None)
```

`diagnose()` prints a full report with suggested SQL when it is the last line of a cell. The result
is also a normal dictionary, so you can use it in code.

With `ai=True`, Databricks `ai_gen()` explains the findings. Pass `endpoint="name"` to use your own
serving endpoint. Only metrics and findings are sent, without row data or table and column names.
Model charges may apply.

## Configuration

Put the settings you want to change in a JSON file and pass it with `--config`:

```json
{
  "history_limit": 1000,
  "max_tables": 200,
  "thresholds": {
    "small_file_bytes": 33554432,
    "vacuum_min_removed_files": 500,
    "clustering_candidate_bytes": 53687091200
  }
}
```

In a notebook:

```python
from delta_vitals import Config, Thresholds, diagnose

config = Config(history_limit=1000, thresholds=Thresholds(vacuum_min_removed_files=500))
diagnose("main.sales.orders", config=config)
```

`history_limit` sets how many commits are read (default: 100). Raise it for busy tables, because
Z-order, OPTIMIZE and VACUUM are only found in the commits that are read. All settings and defaults
are in [config.py](src/delta_vitals/config.py).

## How it works

![Architecture](docs/images/architecture.png)

1. **Table list:** `information_schema`, or `SHOW TABLES` when that isn't available
2. **`DESCRIBE DETAIL`:** size, file count, partitioning, clustering and table properties
3. **`DESCRIBE HISTORY`:** recent writes, MERGE, OPTIMIZE, Z-order and VACUUM

Fixed rules turn this into findings. It reads no rows from your tables, and only `SELECT`, `SHOW`
and `DESCRIBE` statements can be sent. See [security and privacy](docs/security.md).

## Requirements

- Python 3.9 or later
- A Databricks notebook, or a SQL warehouse for the command line
- `SELECT` on the tables you scan; see [permissions](docs/permissions.md)

## Development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Run the same checks as CI. They don't need Databricks:

```bash
ruff check .
mypy
pytest -q
python -m build
```

To test every supported Python version with [uv](https://docs.astral.sh/uv/):

```bash
for v in 3.9 3.10 3.11 3.12; do
  uv run --no-project --isolated --python $v --with-editable ".[dev]" python -m pytest -q
done
```

The two integration tests are skipped unless you point them at a real schema. Set the connection
variables from [Quick start](#on-the-command-line) first:

```bash
pip install -e ".[sql]"
DELTA_VITALS_IT_SCHEMA=your_catalog.your_schema pytest tests/integration
```

## More documentation

- [Health checks and thresholds](docs/checks.md)
- [Authentication](docs/auth.md) and [permissions](docs/permissions.md)
- [Architecture](docs/architecture.md)
- [Compatibility](docs/compatibility.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Changelog](CHANGELOG.md)

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
