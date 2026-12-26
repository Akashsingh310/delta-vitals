# Health checks

Thresholds are starting heuristics. Override them in a JSON config:
`{"thresholds": {"small_file_bytes": 33554432}, "max_tables": 200}`

| Code | Severity | Fires when | Main false positive |
|---|---|---|---|
| SMALL_FILE_SIGNAL | WARNING / HIGH | 10+ files averaging < 16 MiB; HIGH at 1000+ and < 4 MiB | Average hides distribution |
| PARTITIONED_SMALL_TABLE | WARNING | Partitioned and < 1 TiB | Retention or isolation partitioning |
| FREQUENT_SMALL_WRITES | WARNING | 24+ writes < 16 MiB within 24 h | Low-latency streaming |
| MERGE_REWRITE_AMPLIFICATION | WARNING | 3+ MERGEs, median copied/changed >= 10 | Sparse updates |
| TABLE_GROWTH | INFO / WARNING | Versus last snapshot; WARNING at +50% and +1 GiB | Planned backfill |

Informational: ZERO_FILES, FILE_SIZE_BASELINE, UNPARTITIONED_TABLE, PARTITIONING_REVIEW,
LIQUID_CLUSTERING, RECENT_OPTIMIZE, NO_RECENT_OPTIMIZE, ZORDER_FOUND,
TABLE_RECREATED, INSUFFICIENT_METADATA.

## Liquid clustering, Z-order and OPTIMIZE

Every table shows these three lines. Liquid clustering comes from `DESCRIBE DETAIL`. Z-order and
OPTIMIZE come from table history, so "Not found" covers only the inspected commits (100 by
default). To look further back, raise `history_limit` in the config.

The 1 TiB guidance is from
https://docs.databricks.com/aws/en/tables/partitions . History metric names are from
https://docs.databricks.com/aws/en/tables/history-schema . Other thresholds are this project's.

## File-size distribution

Percentiles come from the latest OPTIMIZE commit in history, labelled with its time. They may not
reflect later writes. A current per-file distribution and per-partition skew are **not**
implemented: no supported, metadata-only method was confirmed. Reports list them as unavailable.
