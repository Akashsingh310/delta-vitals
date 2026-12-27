"""Public API."""
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Optional

from .adapters import Adapter, SparkAdapter, TableRef, make_sql_adapter
from .checks import analyze_table
from .checks.history import as_dict, as_list, parse_history
from .config import Config
from .errors import classify, safe_message
from .identifiers import parse, qualified
from .models import ScanReport, TableReport
from .retry import with_retry
from .snapshots import SnapshotStore
from .suggestions import suggest_sql

log = logging.getLogger("delta_vitals")


def _int(value: Any) -> Optional[int]:
    return None if value is None else int(value)


def _liquid_clustering(detail: dict) -> str:
    columns, features = detail.get("clusteringColumns"), detail.get("tableFeatures")
    if as_list(columns):
        return "yes"
    if "clustering" in as_list(features):
        return "enabled_no_keys"
    # Older runtimes return neither field, which is not the same as "no".
    return "unknown" if columns is None and features is None else "no"


def _retention_days(value: Any) -> Optional[float]:
    """Parse delta.deletedFileRetentionDuration; the Delta default is 7 days."""
    if value is None:
        return 7.0
    match = re.fullmatch(r"(?:interval\s+)?'?(\d+(?:\.\d+)?)'?\s+(hour|day|week)s?",
                         str(value).strip(), re.IGNORECASE)
    if not match:
        return None
    return float(match[1]) * {"hour": 1 / 24, "day": 1, "week": 7}[match[2].lower()]


def active_spark() -> Any:
    """The notebook's Spark session, or None outside Spark."""
    try:
        from pyspark.sql import SparkSession
        return SparkSession.getActiveSession()
    except Exception:  # not installed, or not usable here
        return None


def _skip_reason(ref: TableRef) -> Optional[str]:
    """Why an object needs no query, or None if it may be a Delta table."""
    kind, source = ref.table_type.upper(), (ref.data_source_format or "").upper()
    if kind.endswith("VIEW"):
        return f"object is a {kind.lower().replace('_', ' ')}"
    if source and source != "DELTA" and not source.startswith("UNKNOWN"):
        return f"format is {source}, not Delta"
    return None


class HealthChecker:
    """Read-only checker.

    Notebook:  HealthChecker()                   # finds the active Spark session
    External:  HealthChecker(connection="sql")   # reads DATABRICKS_* variables
    """

    def __init__(self, spark: Any = None, connection: str = "auto",
                 config: Optional[Config] = None, adapter: Optional[Adapter] = None,
                 snapshot_path: Optional[str] = None):
        if connection not in ("auto", "sql", "spark"):
            raise ValueError("connection must be 'auto', 'sql' or 'spark'")
        if spark is None and adapter is None and connection != "sql":
            spark = active_spark()
            if spark is None and connection == "spark":
                raise ValueError("No active Spark session found; pass spark=spark")
        self.config = config or Config()
        self.snapshot_path = snapshot_path
        self._connection = connection
        self._spark = spark
        self._adapter = adapter
        self._owns_adapter = False

    def _get_adapter(self) -> Adapter:
        if self._adapter is None:
            if self._spark is not None and self._connection != "sql":
                self._adapter = SparkAdapter(self._spark)
            else:
                self._adapter = make_sql_adapter(self.config.statement_timeout_seconds)
                self._owns_adapter = True
        return self._adapter

    @property
    def execution_mode(self) -> str:
        return self._get_adapter().mode

    def _retry(self, call):
        return with_retry(call, self.config.retries, self.config.backoff_seconds)

    def _inspect(self, adapter: Adapter, parts: list, display: str,
                 now: datetime) -> TableReport:
        """Return a report; raise _NotDelta for objects that should be skipped."""
        quoted = qualified(*parts)
        try:
            detail = self._retry(lambda: adapter.describe_detail(quoted))
            fmt = str(detail.get("format") or "unknown")
            if fmt.lower() != "delta":
                raise _NotDelta(f"format is {fmt}, not Delta")
            raw = detail.get("properties")
            properties = as_dict(raw)
            report = TableReport(
                full_name=display, format=fmt,
                table_size_bytes=_int(detail.get("sizeInBytes")),
                num_files=_int(detail.get("numFiles")),
                partition_columns=as_list(detail.get("partitionColumns")),
                clustering_columns=as_list(detail.get("clusteringColumns")),
                liquid_clustering=_liquid_clustering(detail),
                vacuum_retention_days=_retention_days(
                    properties.get("delta.deletedFileRetentionDuration")),
                deletion_vectors=None if raw is None else str(
                    properties.get("delta.enableDeletionVectors")).lower() == "true",
                table_id=detail.get("id"))
        except _NotDelta:
            raise
        except Exception as exc:
            if re.search(r"EXPECT_TABLE_NOT_VIEW|\bis a view\b", str(exc), re.IGNORECASE):
                raise _NotDelta("object is a view") from exc
            log.warning("Could not inspect %s: %s", display, safe_message(exc))
            return TableReport(full_name=display, status="ERROR", error=safe_message(exc),
                               error_kind=classify(exc))
        history = None
        history_error = None
        try:
            history = parse_history(self._retry(
                lambda: adapter.describe_history(quoted, self.config.history_limit)))
        except Exception as exc:
            history_error = safe_message(exc)
        try:
            analyze_table(report, thresholds=self.config.thresholds, history=history, now=now)
        except Exception as exc:  # odd metadata in one table must not stop the scan
            log.warning("Could not assess %s: %s", display, safe_message(exc))
            return TableReport(full_name=display, format=fmt, status="ERROR",
                               error=f"Checks failed: {safe_message(exc)}", error_kind="unknown")
        report.suggested_sql = suggest_sql({f.code for f in report.findings}, quoted)
        if history_error:
            report.unavailable.append(f"history error: {history_error}")
        return report

    def scan(self, target: str) -> ScanReport:
        catalog, schema = parse(target, 2)
        started = time.monotonic()
        now = datetime.now(timezone.utc)
        adapter = self._get_adapter()
        store = SnapshotStore(self.snapshot_path) if self.snapshot_path else None
        refs = self._retry(lambda: adapter.list_tables(catalog, schema))
        reasons = [_skip_reason(ref) for ref in refs]
        # Views and other formats cost no query, so they do not use up max_tables.
        candidates = [ref for ref, reason in zip(refs, reasons) if reason is None]
        selected = candidates[: self.config.max_tables]

        def one(ref: TableRef):
            display = f"{catalog}.{schema}.{ref.name}"
            try:
                return self._inspect(adapter, [catalog, schema, ref.name], display, now), None
            except _NotDelta as exc:
                return None, {"table": display, "reason": str(exc)}

        # A SQL connection is not shared across threads.
        workers = self.config.max_workers if adapter.mode == "spark" else 1
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(one, selected))
        else:
            results = [one(ref) for ref in selected]

        reports = [r for r, _ in results if r is not None]
        skipped = [{"table": f"{catalog}.{schema}.{ref.name}", "reason": reason}
                   for ref, reason in zip(refs, reasons) if reason is not None]
        skipped += [s for _, s in results if s is not None]
        if store:
            for report in reports:
                store.compare_and_add(report, self.config.thresholds, now)
            store.save()
        return ScanReport(
            target=target, execution_mode=adapter.mode,
            tables_scanned=sum(r.status != "ERROR" for r in reports),
            tables_skipped=len(skipped), tables=reports, skipped=skipped,
            tables_discovered=len(refs), tables_truncated=len(candidates) - len(selected),
            duration_seconds=round(time.monotonic() - started, 2),
            generated_at=now.isoformat())

    def scan_table(self, full_name: str) -> TableReport:
        parts = parse(full_name, 3)
        now = datetime.now(timezone.utc)
        store = SnapshotStore(self.snapshot_path) if self.snapshot_path else None
        adapter = self._get_adapter()
        try:
            report = self._inspect(adapter, parts, full_name, now)
            if report.status == "ERROR":
                self._raise_if_view(adapter, parts)
        except _NotDelta as exc:
            return TableReport(full_name=full_name, status="SKIPPED", error=str(exc),
                               error_kind="unsupported")
        if store:
            store.compare_and_add(report, self.config.thresholds, now)
            store.save()
        return report

    def _raise_if_view(self, adapter: Adapter, parts: list) -> None:
        """A schema scan knows object types up front; for one table, ask only after a failure."""
        try:
            kind = adapter.object_type(*parts)
        except Exception:  # best effort, for example hive_metastore
            return
        reason = _skip_reason(TableRef(parts[-1], kind))
        if reason:
            raise _NotDelta(reason)

    def close(self) -> None:
        if self._owns_adapter and self._adapter is not None:
            self._adapter.close()
            self._adapter = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()


class _NotDelta(Exception):
    pass
