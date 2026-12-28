# Changelog

## 1.2.1
No changes to the Python code or health checks.
### Added
- Documentation site at https://akashsingh310.github.io/delta-vitals/, with a guide to finding small
  files in a Delta table.
- Google Search Console verification file for the documentation site.
### Changed
- Clearer PyPI description and keywords, with links to the documentation.
### Fixed
- The report image in the README links to the image file, so it can show on PyPI.

## 1.2.0
### Added
- Suggested SQL appears in command line, HTML and JSON reports, not only in `diagnose()`.
### Changed
- `history_limit` is 1000 by default instead of 100, so VACUUM can be judged on busier tables.
- A table is `PARTIAL` when its VACUUM retention setting cannot be read.
- Views and non-Delta objects no longer count towards `max_tables`.
### Fixed
- `diagnose()` on a view returns SKIPPED instead of ERROR.
- An invented finding code in an AI answer drops that cause instead of the whole answer.
- Single-table reports show the real mode and count skipped objects.

## 1.1.1
### Fixed
- The command line marked every table as ERROR when PyArrow was not installed, because the SQL
  connector then returns arrays and maps as JSON text.
- AI explanations accept replies from reasoning models, extra keys and reworded causes. Only causes
  tied to a real finding are shown.
- VACUUM is no longer recommended for files already removed by a run with a shorter `RETAIN`.
### Changed
- Tables under 128 MiB with fewer than 1,000 files no longer get a small-file warning. The new
  `small_file_min_table_bytes` threshold controls this.
- A table is `PARTIAL` instead of `OK` when too few commits were read to judge VACUUM.

## 1.1.0
- `HealthChecker()` finds the active Spark session in a notebook, as `diagnose()` does. Without one
  it still uses the SQL warehouse. `spark=` and `connection="sql"` override this.

## 1.0.0
### Security
- `DatabricksServingProvider` no longer follows redirects, which could send the bearer token to
  another host. It also validates the host and endpoint and limits the response size.
- The read-only guard rejects string literals, comments and unbalanced quotes, which could hide a
  second statement.
- More secret formats are redacted from errors: quoted JSON values, basic auth, passwords in URLs
  and Databricks OAuth secrets.
- Control characters in AI text and suggested SQL are no longer printed.
- `DATABRICKS_SERVER_HOSTNAME` is validated. An `https://` prefix is accepted.
- CI actions are pinned to commits, and the build runs without publishing rights.
### Fixed
- A very long VACUUM retention, or any other failure while checking one table, no longer stops the
  whole scan. That table is reported as ERROR.
- Numbers such as 14031 in an error are no longer mistaken for an HTTP status.
- Missing output or snapshot folders are reported before the scan starts.
- Malformed snapshot files give a clear error and are left unchanged.
### Changed
- Settings must be finite numbers of 0 or more. Wrong types are rejected when the config is created.

## 0.7.0
- Every table now shows the last VACUUM.
- New recommendations: `VACUUM_RECOMMENDED`, `SHORT_VACUUM_RETENTION`,
  `CLUSTERING_NOT_MAINTAINED`, `LIQUID_CLUSTERING_CANDIDATE` and `DELETION_VECTORS_OFF`.
  `diagnose()` adds suggested SQL for each. Nothing is executed.

## 0.6.0
- Every table now shows liquid clustering, Z-order and the last OPTIMIZE, including when they are
  absent or unknown.
- New `ZORDER_FOUND` finding with the Z-order columns and time.

## 0.5.1
- `diagnose(..., endpoint="name")` uses `ai_query()` with that serving endpoint.

## 0.5.0
- `diagnose(..., ai=True)` adds an explanation from Databricks `ai_gen()`.

## 0.4.1
- A `diagnose()` call on the last line of a cell now shows the full report.

## 0.4.0
- `diagnose()` one-line library call with suggested (never executed) SQL.

## 0.3.0
### Added
History checks, snapshots, HTML report, versioned JSON schema, opt-in AI layer, OAuth M2M,
retries, redaction, config file, CLI options, CI, docs.
### Changed
- Views and non-Delta tables go to `skipped` instead of appearing as errors.
- `tables_scanned` no longer counts errored tables.
- Partitioned tables under 1 TiB now raise a WARNING.
- Missing history gives PARTIAL instead of OK.
### Fixed
Array metadata from the SQL connector; identifiers containing dots.
