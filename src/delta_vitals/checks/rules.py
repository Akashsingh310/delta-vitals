"""Deterministic checks. Thresholds are heuristics, not universal Databricks limits."""
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import List, Optional

from ..config import MIB, Thresholds
from ..models import Finding, TableReport
from .history import Commit

DEFAULT_SMALL_FILE_BYTES = Thresholds.small_file_bytes
DEFAULT_MIN_FILE_COUNT = Thresholds.min_file_count
_WRITES = ("WRITE", "STREAMING UPDATE")


def analyze_table(report: TableReport, small_file_bytes: Optional[int] = None,
                  min_file_count: Optional[int] = None,
                  thresholds: Optional[Thresholds] = None,
                  history: Optional[List[Commit]] = None,
                  now: Optional[datetime] = None) -> TableReport:
    """Add findings and a status. `history=None` means history was not collected."""
    if report.error:
        report.status = "ERROR"
        return report
    base = thresholds or Thresholds()
    t = Thresholds(**{**base.__dict__,
                      **({"small_file_bytes": small_file_bytes} if small_file_bytes else {}),
                      **({"min_file_count": min_file_count} if min_file_count else {})})
    add = report.findings.append
    partial = False

    if report.num_files is None or report.table_size_bytes is None:
        partial = True
        report.unavailable.append("file count / table size")
        add(Finding("INSUFFICIENT_METADATA", "INFO", "Insufficient metadata",
                    "File count or table size was not returned.",
                    "Check table permissions and runtime support.", confidence="high"))
    else:
        _file_checks(report, t, report.num_files, report.table_size_bytes)
    _layout_checks(report, t)

    if history is None:
        partial = True
        report.unavailable.append("table history (write churn, maintenance, distribution)")
    else:
        _history_checks(report, t, history, now or datetime.now(timezone.utc))
    if report.partition_columns:
        report.unavailable.append("per-partition sizes and skew")
    if report.file_distribution is None:
        report.unavailable.append("current per-file size distribution")

    severities = {f.severity for f in report.findings}
    report.status = ("NEEDS_ATTENTION" if "HIGH" in severities else
                     "REVIEW" if "WARNING" in severities else
                     "PARTIAL" if partial else "OK")
    return report


def _file_checks(report: TableReport, t: Thresholds, count: int, size: int) -> None:
    add = report.findings.append
    if count == 0:
        add(Finding("ZERO_FILES", "INFO", "No data files reported",
                    "The table may be empty; zero files is not automatically an issue.",
                    "Confirm whether the table is expected to contain data.",
                    {"num_files": 0}, "high"))
        return
    average = report.average_file_size_bytes = size / count
    evidence = {"num_files": count, "average_file_size_bytes": average,
                "heuristic_min_files": t.min_file_count,
                "heuristic_max_average_bytes": t.small_file_bytes}
    if count >= t.min_file_count and average < t.small_file_bytes:
        severe = count >= t.severe_file_count and average < t.severe_file_bytes
        add(Finding(
            "SMALL_FILE_SIGNAL", "HIGH" if severe else "WARNING",
            "Possible small-file accumulation",
            f"{count:,} files average {average / MIB:.1f} MiB. This can add file-management and "
            "query-planning overhead, depending on workload and layout.",
            "If query metrics show impact, evaluate optimized writes, auto compaction or a "
            "controlled OPTIMIZE. Measure before and after.",
            evidence, "medium",
            caveats="An average hides the distribution. Some tables are small-filed by design.",
            investigate="Check ingestion frequency and files read in query profiles.",
            risk="OPTIMIZE uses compute and can conflict with some concurrent writes."))
    else:
        add(Finding("FILE_SIZE_BASELINE", "INFO", "File-size baseline collected",
                    "No small-file heuristic was triggered. This does not prove the table is "
                    "optimal.", "Track file metrics over time alongside query performance.",
                    evidence, "medium"))


def _layout_checks(report: TableReport, t: Thresholds) -> None:
    add, cols, size = report.findings.append, report.partition_columns, report.table_size_bytes
    if report.clustering_columns:
        add(Finding("LIQUID_CLUSTERING", "INFO", "Liquid clustering keys present",
                    "Clustering columns: " + ", ".join(report.clustering_columns),
                    "Confirm the keys still match common query filters.",
                    {"clustering_columns": report.clustering_columns}, "high"))
    elif not cols:
        add(Finding("UNPARTITIONED_TABLE", "INFO", "Table is unpartitioned",
                    "An unpartitioned Delta table is not inherently unhealthy.",
                    "Keep the layout unless workload measurements justify a change.",
                    {"partition_columns": []}, "high"))
    elif size is not None and size < t.partition_min_table_bytes:
        add(Finding(
            "PARTITIONED_SMALL_TABLE", "WARNING", "Partitioned below the guidance size",
            f"Partitioned by {', '.join(cols)} at {size / 1024 ** 3:.1f} GiB. Databricks guidance "
            "advises against partitioning tables under 1 TB.",
            "Review query filters. For supported environments, evaluate liquid clustering.",
            {"partition_columns": cols, "table_size_bytes": size,
             "heuristic_min_bytes": t.partition_min_table_bytes}, "medium",
            caveats="Partitioning can still serve retention or isolation needs.",
            investigate="Count partitions and check which filters queries actually use.",
            risk="Changing layout rewrites data and may affect downstream readers."))
    else:
        add(Finding("PARTITIONING_REVIEW", "INFO", "Validate partitioning strategy",
                    "Partition columns: " + ", ".join(cols) + ". Metadata alone cannot show skew "
                    "or cardinality.", "Assess partition sizes and common query filters.",
                    {"partition_columns": cols}, "high"))


def _history_checks(report: TableReport, t: Thresholds, history: List[Commit],
                    now: datetime) -> None:
    add = report.findings.append
    cutoff = now - timedelta(hours=t.churn_window_hours)
    small = [c for c in history
             if c.operation in _WRITES and c.timestamp and c.timestamp >= cutoff
             and "numOutputBytes" in c.metrics
             and c.metrics["numOutputBytes"] < t.small_write_bytes]
    if len(small) >= t.churn_min_commits:
        add(Finding(
            "FREQUENT_SMALL_WRITES", "WARNING", "Frequent small writes",
            f"{len(small)} writes under {t.small_write_bytes / MIB:.0f} MiB in the last "
            f"{t.churn_window_hours} hours.",
            "Consider a longer trigger interval, batching, or optimized writes.",
            {"small_commits": len(small), "window_hours": t.churn_window_hours}, "high",
            caveats="Low-latency pipelines may need this write pattern.",
            investigate="Identify the writer and its latency requirement.",
            risk="Batching increases data latency."))

    ratios = []
    for c in history:
        m = c.metrics
        if c.operation == "MERGE" and "numTargetRowsCopied" in m:
            changed = sum(m.get(k, 0) for k in (
                "numTargetRowsInserted", "numTargetRowsUpdated", "numTargetRowsDeleted"))
            ratios.append(m["numTargetRowsCopied"] / max(changed, 1))
    if len(ratios) >= t.merge_min_commits and median(ratios) >= t.merge_copy_ratio:
        add(Finding(
            "MERGE_REWRITE_AMPLIFICATION", "WARNING", "MERGE rewrites many unchanged rows",
            f"Across {len(ratios)} recent MERGEs, a median {median(ratios):.0f} rows were copied "
            "per changed row.",
            "Review merge predicates, data layout and deletion-vector support.",
            {"merge_commits": len(ratios), "median_copy_ratio": round(median(ratios), 1)}, "medium",
            caveats="Sparse updates over a wide key range can be unavoidable.",
            investigate="Compare MERGE duration and files rewritten in history.",
            risk="Enabling table features can affect older readers."))

    report.commits_inspected = len(history)
    optimizes = [c for c in history if c.operation == "OPTIMIZE"]
    if not optimizes:
        add(Finding(
            "NO_RECENT_OPTIMIZE", "INFO", "No OPTIMIZE in the inspected history",
            f"None found in {len(history)} inspected commits.",
            "Check whether predictive optimization or auto compaction already covers this table.",
            {"commits_inspected": len(history)}, "low",
            caveats="History is limited; auto compaction or older runs may not appear."))
        return
    latest = optimizes[0]  # history is newest first
    when = latest.timestamp.isoformat() if latest.timestamp else "unknown time"
    report.last_optimize = {"timestamp": when, "version": latest.version, "auto": latest.auto}
    add(Finding("RECENT_OPTIMIZE", "INFO", "OPTIMIZE found in history",
                f"Latest inspected OPTIMIZE: {when}.", "Avoid scheduling duplicate maintenance.",
                {"version": latest.version, "timestamp": when}, "high"))
    zorder = next((c for c in optimizes if c.zorder_columns), None)
    if zorder:
        report.zorder_columns = zorder.zorder_columns
        report.last_zorder = zorder.timestamp.isoformat() if zorder.timestamp else "unknown time"
        add(Finding("ZORDER_FOUND", "INFO", "Z-order found in history",
                    f"Z-ordered by {', '.join(zorder.zorder_columns)} at {report.last_zorder}.",
                    "Confirm the columns still match common query filters.",
                    {"zorder_columns": zorder.zorder_columns, "version": zorder.version}, "high",
                    caveats="Data written after that run is not Z-ordered."))
    keys = ("minFileSize", "p25FileSize", "p50FileSize", "p75FileSize", "maxFileSize")
    if all(k in latest.metrics for k in keys) and latest.metrics["p50FileSize"] > 0:
        report.file_distribution = {"source": "latest OPTIMIZE commit", "as_of": when,
                                    **{k: int(latest.metrics[k]) for k in keys}}
