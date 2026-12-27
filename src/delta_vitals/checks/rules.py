"""Table checks. Default thresholds are in config.py."""
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import List, Optional

from ..config import MIB, Thresholds
from ..models import Finding, TableReport
from .history import Commit

DEFAULT_SMALL_FILE_BYTES = Thresholds.small_file_bytes
DEFAULT_MIN_FILE_COUNT = Thresholds.min_file_count
_WRITES = ("WRITE", "STREAMING UPDATE")
_CHANGES = (*_WRITES, "MERGE", "UPDATE")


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
    _retention_check(report)

    if history is None:
        partial = True
        report.unavailable.append("table history (write churn, maintenance, distribution)")
    else:
        assessed = _history_checks(report, t, history, now or datetime.now(timezone.utc))
        partial = partial or not assessed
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
    small = count >= t.min_file_count and average < t.small_file_bytes
    tiny = size < t.small_file_min_table_bytes and count < t.severe_file_count
    if small and not tiny:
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
                    "The files are small, but so is the table, so compacting it would gain little."
                    if small else
                    "The file count and average size are within the small-file limits.",
                    "Track file metrics over time alongside query performance.",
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
        if (report.liquid_clustering == "no" and size is not None
                and size >= t.clustering_candidate_bytes):
            add(Finding(
                "LIQUID_CLUSTERING_CANDIDATE", "INFO", "Consider liquid clustering",
                f"The table is {size / 1024 ** 3:.0f} GiB with no partitioning or clustering, so "
                "selective queries may read more files than needed.",
                "If queries often filter on the same columns, evaluate liquid clustering on them.",
                {"table_size_bytes": size, "heuristic_min_bytes": t.clustering_candidate_bytes},
                "low", caveats="Table metadata does not show how queries filter.",
                investigate="Check common filters and files pruned in query profiles.",
                risk="Existing data is reclustered over time, which uses compute."))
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


def _retention_check(report: TableReport) -> None:
    days = report.vacuum_retention_days
    if days is not None and days < 7:
        report.findings.append(Finding(
            "SHORT_VACUUM_RETENTION", "WARNING", "VACUUM retention is under 7 days",
            f"Deleted files are kept for {days:g} days. VACUUM can remove files that time travel, "
            "slow streams or long-running jobs still need.",
            "Use at least the 7-day default unless a short retention is intended.",
            {"retention_days": days}, "high",
            caveats="Some tables use a short retention on purpose, for example for privacy rules.",
            investigate="Check the longest-running reader and the time travel you rely on.",
            risk="A longer retention keeps more files in storage."))


def _vacuum_checks(report: TableReport, t: Thresholds, history: List[Commit],
                   now: datetime) -> bool:
    """Return False when the inspected history is too short to tell whether VACUUM is due."""
    index = next((i for i, c in enumerate(history)
                  if c.operation == "VACUUM END" and not c.failed), None)
    done = start = None
    if index is not None:
        done = history[index]
        start = next((c for c in history[index:] if c.operation == "VACUUM START"), None)
        report.last_vacuum = done.timestamp.isoformat() if done.timestamp else "unknown time"
    if report.vacuum_retention_days is None:
        report.unavailable.append("VACUUM assessment (retention setting not understood)")
        return True
    # The property is free text set by table owners; cap it so date arithmetic cannot overflow.
    retention = timedelta(days=min(report.vacuum_retention_days, 36500))
    cutoff = now - retention
    # The last VACUUM already removed whatever was past retention when it ran.
    # RETAIN on that run overrides the table's retention.
    used = retention if start is None or start.retain_days is None else timedelta(
        days=min(start.retain_days, 36500))
    cleaned = done.timestamp - used if done and done.timestamp else None
    files = size = 0
    for c in history:
        if c.timestamp and c.timestamp <= cutoff and (cleaned is None or c.timestamp > cleaned):
            m = c.metrics
            files += int(m.get("numRemovedFiles", m.get("numTargetFilesRemoved", 0)))
            size += int(m.get("numRemovedBytes", m.get("numTargetBytesRemoved", 0)))
    if files >= max(t.vacuum_min_removed_files,
                    t.vacuum_min_removed_ratio * (report.num_files or 0)):
        amount = f" (at least {size / 1024 ** 3:.1f} GiB)" if size else ""
        report.findings.append(Finding(
            "VACUUM_RECOMMENDED", "WARNING", "VACUUM recommended",
            f"{files:,} replaced files{amount} are past the {report.vacuum_retention_days:g}-day "
            "retention with no later VACUUM in the inspected history. They may still use storage.",
            "Preview with VACUUM ... DRY RUN, then run VACUUM if the result is expected.",
            {"removed_files_past_retention": files, "removed_bytes_reported": size,
             "retention_days": report.vacuum_retention_days, "last_vacuum": report.last_vacuum},
            "medium",
            caveats="Predictive optimization may already handle this, and some environments do "
                    "not record VACUUM in history.",
            investigate="Check whether predictive optimization or a scheduled job runs VACUUM.",
            risk="VACUUM permanently deletes files, so older versions can no longer be read."))
        return True
    if done:  # a recent VACUUM shows that maintenance is running
        return True
    dated = [(c.timestamp, c.version) for c in history if c.timestamp]
    if dated and dated[-1][0] > cutoff and dated[-1][1]:  # version 0 = full history
        report.unavailable.append(
            "VACUUM assessment (inspected history is shorter than retention; "
            "raise history_limit)")
        return False
    return True


def _clustering_maintenance(report: TableReport, t: Thresholds, history: List[Commit]) -> None:
    if not report.clustering_columns:
        return
    writes = 0
    for c in history:
        if c.operation == "OPTIMIZE" and not c.auto:
            break
        writes += c.operation in _CHANGES
    if writes >= t.clustering_max_unoptimized_writes:
        report.findings.append(Finding(
            "CLUSTERING_NOT_MAINTAINED", "WARNING", "Clustered table needs OPTIMIZE",
            f"{writes} writes since the last OPTIMIZE in the inspected history. New data may not "
            "be clustered until OPTIMIZE runs.",
            "Schedule OPTIMIZE, or use predictive optimization where it is supported.",
            {"writes_since_optimize": writes,
             "heuristic_max_writes": t.clustering_max_unoptimized_writes}, "medium",
            caveats="Some writes cluster data as they land.",
            investigate="Check whether predictive optimization is enabled for this table.",
            risk="OPTIMIZE uses compute."))


def _history_checks(report: TableReport, t: Thresholds, history: List[Commit],
                    now: datetime) -> bool:
    """Return False when part of the assessment was not possible."""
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

        if report.deletion_vectors is False:
            add(Finding(
                "DELETION_VECTORS_OFF", "INFO", "Deletion vectors are off",
                "MERGE copies many unchanged rows and deletion vectors are not enabled.",
                "Evaluate deletion vectors, which can avoid rewriting whole files.",
                {"deletion_vectors": False}, "medium",
                caveats="The benefit depends on the runtime and the MERGE pattern.",
                investigate="Check that every reader and writer supports deletion vectors.",
                risk="Upgrades the table protocol; older clients may lose access."))

    report.commits_inspected = len(history)
    assessed = _vacuum_checks(report, t, history, now)
    _clustering_maintenance(report, t, history)
    optimizes = [c for c in history if c.operation == "OPTIMIZE"]
    if not optimizes:
        add(Finding(
            "NO_RECENT_OPTIMIZE", "INFO", "No OPTIMIZE in the inspected history",
            f"None found in {len(history)} inspected commits.",
            "Check whether predictive optimization or auto compaction already covers this table.",
            {"commits_inspected": len(history)}, "low",
            caveats="History is limited; auto compaction or older runs may not appear."))
        return assessed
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
    return assessed
