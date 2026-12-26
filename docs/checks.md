# Health checks

Thresholds are starting heuristics. Override them in a JSON config:
`{"thresholds": {"small_file_bytes": 33554432}, "max_tables": 200}`

| Code | Severity | Fires when | Main false positive |
|---|---|---|---|
| SMALL_FILE_SIGNAL | WARNING / HIGH | 10+ files averaging < 16 MiB; HIGH at 1000+ and < 4 MiB | Average hides distribution |
| PARTITIONED_SMALL_TABLE | WARNING | Partitioned and < 1 TiB | Retention or isolation partitioning |
| FREQUENT_SMALL_WRITES | WARNING | 24+ writes < 16 MiB within 24 h | Low-latency streaming |
| MERGE_REWRITE_AMPLIFICATION | WARNING | 3+ MERGEs, median copied/changed >= 10 | Sparse updates |
| VACUUM_RECOMMENDED | WARNING | 100+ replaced files past retention, at least 20% of current files, no later VACUUM | VACUUM not recorded in history |
| SHORT_VACUUM_RETENTION | WARNING | `delta.deletedFileRetentionDuration` under 7 days | Short retention on purpose |
| CLUSTERING_NOT_MAINTAINED | WARNING | Liquid clustering and 24+ writes since OPTIMIZE | Data clustered on write |
| LIQUID_CLUSTERING_CANDIDATE | INFO | 100+ GiB, not partitioned or clustered | Queries read the whole table |
| DELETION_VECTORS_OFF | INFO | MERGE_REWRITE_AMPLIFICATION fires and deletion vectors are off | Older clients need access |
| TABLE_GROWTH | INFO / WARNING | Versus last snapshot; WARNING at +50% and +1 GiB | Planned backfill |

Informational: ZERO_FILES, FILE_SIZE_BASELINE, UNPARTITIONED_TABLE, PARTITIONING_REVIEW,
LIQUID_CLUSTERING, RECENT_OPTIMIZE, NO_RECENT_OPTIMIZE, ZORDER_FOUND,
TABLE_RECREATED, INSUFFICIENT_METADATA.

## Liquid clustering, Z-order, OPTIMIZE and VACUUM

Every table shows these four lines. Liquid clustering comes from `DESCRIBE DETAIL`. Z-order,
OPTIMIZE and VACUUM come from table history, so "Not found" covers only the inspected commits (100 by
default). To look further back, raise `history_limit` in the config.

VACUUM is judged from evidence, not a timer: the tool counts files that commits replaced, that are
now past the table's retention, and that no later VACUUM covers. If the inspected history is
shorter than the retention, the report lists the VACUUM assessment as unavailable.

The 1 TiB guidance is from
https://docs.databricks.com/aws/en/tables/partitions . History metric names are from
https://docs.databricks.com/aws/en/tables/history-schema . Other thresholds are this project's.

## File-size distribution

Percentiles come from the latest OPTIMIZE commit in history, labelled with its time. They may not
reflect later writes. A current per-file distribution and per-partition skew are **not**
implemented: no supported, metadata-only method was confirmed. Reports list them as unavailable.
