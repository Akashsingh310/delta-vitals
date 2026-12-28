# delta-vitals: Delta Lake health checks for Databricks
 
[![PyPI](https://img.shields.io/pypi/v/delta-vitals)](https://pypi.org/project/delta-vitals/)
[![Python](https://img.shields.io/pypi/pyversions/delta-vitals)](https://pypi.org/project/delta-vitals/)
[![CI](https://github.com/Akashsingh310/delta-vitals/actions/workflows/ci.yml/badge.svg)](https://github.com/Akashsingh310/delta-vitals/actions/workflows/ci.yml)
 
Read-only health checks for Delta tables on Databricks, from a notebook or the command line.
 
It scans one table or a whole schema and looks at:
 
- small files
- when OPTIMIZE and VACUUM last ran, and whether they are due
- liquid clustering and Z-order columns
- partitioning on tables that are too small for it
- frequent small writes and expensive MERGEs
- table growth between scans (optional)
 
Findings include the numbers they are based on. Reports also include suggested SQL, which you can
review and run yourself. delta-vitals never changes your tables.
 
![delta-vitals health report for a Databricks Delta table](https://raw.githubusercontent.com/Akashsingh310/delta-vitals/main/docs/images/report.png)
 
New here? Read [how to check Delta table health in Databricks](https://medium.com/databrickscommunity/i-built-delta-vitals-an-open-source-health-checker-for-delta-lake-tables-in-databricks-1635ca1e91b9), or see the [documentation](https://akashsingh310.github.io/delta-vitals/).
 
## Installation
 
In a Databricks notebook:
 
```python
%pip install delta-vitals
```
 
If you are upgrading, restart Python afterwards with `dbutils.library.restartPython()`.
 
For the command line, include the SQL warehouse connector:
 
```bash
pip install "delta-vitals[sql]"
```
 
<details>
<summary>If your workspace can't reach PyPI</summary>
 
Build a wheel from a clone of the [repository](https://github.com/Akashsingh310/delta-vitals):
 
```bash
pip install build
python -m build --wheel    # creates dist/delta_vitals-<version>-py3-none-any.whl
```
 
Upload it to a Unity Catalog volume and install it from there:
 
```python
%pip install /Volumes/<catalog>/<schema>/<volume>/delta_vitals-<version>-py3-none-any.whl
```
 
</details>
 
## Quick start
 
### In a notebook
 
```python
from delta_vitals import diagnose
 
diagnose("main.sales.orders")    # one table
```
 
```python
diagnose("main.sales")           # every table in a schema
```
 
Keep `diagnose()` on the last line of a cell to see the report.
 
To save or display a report:
 
```python
from delta_vitals import HealthChecker
 
report = HealthChecker().scan("main.sales")
report.to_json("/tmp/delta-vitals-report.json")
displayHTML(report.to_html())
```
 
### Track growth between scans
 
```python
diagnose("main.sales.orders", snapshot_path="/path/to/snapshots.json")
```
 
The first scan saves the table's size, and later scans are compared with it. Use the same file for
every scan, and keep it somewhere permanent. On the command line, use `--history`.
 
### Add an AI explanation
 
```python
diagnose("main.sales.orders", ai=True)
```
 
This uses the built-in Databricks `ai_gen()` function. To choose a model serving endpoint instead,
pass `endpoint="your-endpoint-name"`. Only metrics and findings are sent, without row data or table
and column names. Model charges may apply. AI explanations work in notebooks, not on the command line.
 
### On the command line
 
The CLI connects through a SQL warehouse. This example uses a service principal. See
[authentication](https://github.com/Akashsingh310/delta-vitals/blob/main/docs/auth.md) for personal
access tokens.
 
```bash
export DATABRICKS_SERVER_HOSTNAME=...
export DATABRICKS_HTTP_PATH=...
export DATABRICKS_CLIENT_ID=...
export DATABRICKS_CLIENT_SECRET=...
 
delta-vitals scan --table main.sales.orders
delta-vitals scan --schema main.sales --format html --output report.html
```
 
### Without Databricks
 
The demo scans made-up tables and writes an HTML and a JSON report. It isn't part of the installed
package, so run it from a clone of the repository:
 
```bash
git clone https://github.com/Akashsingh310/delta-vitals.git
cd delta-vitals
pip install .
python examples/demo_offline.py
```
 
Then open `demo-report.html` in a browser.
 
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
 
## What it checks
 
| Finding | Severity | When it appears |
|---|---|---|
| Possible small-file accumulation | WARNING or HIGH | 10+ files averaging under 16 MiB, in a table of 128 MiB or more (or 1,000+ files). HIGH at 1,000+ files averaging under 4 MiB |
| VACUUM recommended | WARNING | 100+ replaced files past retention, at least 20% of the current file count |
| VACUUM retention is under 7 days | WARNING | The table property is set below the default |
| Clustered table needs OPTIMIZE | WARNING | 24+ writes since the last OPTIMIZE |
| Partitioned below the guidance size | WARNING | Partitioned table under 1 TiB |
| Frequent small writes | WARNING | 24+ writes under 16 MiB in 24 hours |
| MERGE rewrites many unchanged rows | WARNING | 3+ MERGEs copying a median of 10+ rows per changed row |
| Change since last snapshot | INFO or WARNING | With a snapshot file. WARNING at 50%+ and 1+ GiB of growth |
| Consider liquid clustering | INFO | 100+ GiB with no partitioning or clustering |
| Deletion vectors are off | INFO | MERGE rewrites many rows and the feature is off |
 
These limits are starting points, and you can [change them](#configuration).
[Health checks](https://github.com/Akashsingh310/delta-vitals/blob/main/docs/checks.md) explains the
checks and their usual false positives.
 
Each table also gets an overall status:
 
| Status | Meaning |
|---|---|
| `NEEDS_ATTENTION` | At least one HIGH finding |
| `REVIEW` | At least one WARNING, and no HIGH finding |
| `PARTIAL` | No HIGH or WARNING finding, but some evidence was missing, for example table history |
| `OK` | No HIGH or WARNING finding |
| `ERROR` | The table could not be read |
| `SKIPPED` | A view or a non-Delta table, so it wasn't scanned |
 
## Limitations
 
- Findings are signals to investigate, not proof of a performance problem.
- Frequent small MERGE commits aren't detected yet.
- Partition skew and the current file-size distribution aren't measured.
- Only the commits within `history_limit` are checked.
- It doesn't know which columns your queries filter on.
 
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
diagnose(name, ai=False, endpoint="", config=None, snapshot_path=None)
```
 
| Argument | Use |
|---|---|
| `name` | `catalog.schema.table`, or `catalog.schema` for every table |
| `ai` | Add an explanation from `ai_gen()` |
| `endpoint` | Add an explanation from this model serving endpoint |
| `config` | A `Config` with your own limits |
| `snapshot_path` | A file for tracking growth between scans |
 
The result is a normal dictionary, so you can also use it in code.
 
## Configuration
 
In a notebook:
 
```python
from delta_vitals import Config, Thresholds, diagnose
 
config = Config(history_limit=2000, thresholds=Thresholds(vacuum_min_removed_files=500))
diagnose("main.sales.orders", config=config)
```
 
On the command line, put the settings you want to change in a JSON file and pass it with `--config`:
 
```json
{
  "history_limit": 2000,
  "max_tables": 200,
  "thresholds": {
    "small_file_bytes": 33554432,
    "vacuum_min_removed_files": 500,
    "clustering_candidate_bytes": 53687091200
  }
}
```
 
`history_limit` sets how many commits are read (default: 1000). Raise it for very busy tables, because
Z-order, OPTIMIZE and VACUUM are only found in the commits that are read. Lower it if scans are slow.
 
All settings and defaults are in
[config.py](https://github.com/Akashsingh310/delta-vitals/blob/main/src/delta_vitals/config.py).
 
## How it works
 
![Architecture](https://raw.githubusercontent.com/Akashsingh310/delta-vitals/main/docs/images/architecture.png)
 
1. Lists tables from `information_schema`, or `SHOW TABLES` when that isn't available
2. Runs `DESCRIBE DETAIL` for size, file count, partitioning, clustering and table properties
3. Runs `DESCRIBE HISTORY` for recent writes, MERGE, OPTIMIZE, Z-order and VACUUM
4. Applies the rules in `checks/` and builds the report
 
The scan reads no rows from your tables and sends only `SELECT`, `SHOW` and `DESCRIBE` statements.
Optional AI calls are separate. See
[security and privacy](https://github.com/Akashsingh310/delta-vitals/blob/main/docs/security.md).
 
## Requirements
 
- Python 3.9 or later
- PySpark 3.4 or later in notebooks
- A Databricks notebook, or a SQL warehouse for the command line
- `USE CATALOG`, `USE SCHEMA` and `SELECT` on the tables you scan; see
  [permissions](https://github.com/Akashsingh310/delta-vitals/blob/main/docs/permissions.md)
 
## More documentation
 
- [Health checks and thresholds](https://github.com/Akashsingh310/delta-vitals/blob/main/docs/checks.md)
- [Authentication](https://github.com/Akashsingh310/delta-vitals/blob/main/docs/auth.md) and [permissions](https://github.com/Akashsingh310/delta-vitals/blob/main/docs/permissions.md)
- [Architecture](https://github.com/Akashsingh310/delta-vitals/blob/main/docs/architecture.md)
- [Compatibility](https://github.com/Akashsingh310/delta-vitals/blob/main/docs/compatibility.md)
- [Troubleshooting](https://github.com/Akashsingh310/delta-vitals/blob/main/docs/troubleshooting.md)
- [Changelog](https://github.com/Akashsingh310/delta-vitals/blob/main/CHANGELOG.md)
 
## Questions and bugs
 
Open an [issue](https://github.com/Akashsingh310/delta-vitals/issues). Remove tokens and private table
names first. For a security problem, follow
[SECURITY.md](https://github.com/Akashsingh310/delta-vitals/blob/main/SECURITY.md) instead.
 
## Contributing
 
Contributions are welcome. Start with
[CONTRIBUTING.md](https://github.com/Akashsingh310/delta-vitals/blob/main/CONTRIBUTING.md).
 
<details>
<summary>Development setup and tests</summary>
 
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
for v in 3.9 3.10 3.11 3.12 3.13 3.14; do
  uv run --no-project --isolated --python $v --with-editable ".[dev]" python -m pytest -q
done
```
 
The two integration tests are skipped unless you point them at a real schema. Set the connection
variables from [On the command line](#on-the-command-line) first:
 
```bash
pip install -e ".[sql]"
DELTA_VITALS_IT_SCHEMA=your_catalog.your_schema pytest tests/integration
```
 
</details>
 
## License
 
[MIT](https://github.com/Akashsingh310/delta-vitals/blob/main/LICENSE)
 
delta-vitals is an independent project and isn't affiliated with Databricks.
 
