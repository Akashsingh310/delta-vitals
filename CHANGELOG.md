# Changelog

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
