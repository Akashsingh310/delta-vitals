"""Optional growth tracking in a local JSON file chosen by the user."""
import json
import os
import tempfile
from datetime import datetime
from typing import Dict, List

from .config import Thresholds
from .errors import ConfigError
from .models import Finding, TableReport

KEEP = 50


class SnapshotStore:
    def __init__(self, path: str):
        self.path = path
        self.data: Dict[str, List[dict]] = {}
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as handle:
                    self.data = json.load(handle)["tables"]
            except (ValueError, KeyError, OSError) as exc:
                # Refuse to overwrite a file we cannot understand.
                raise ConfigError(f"Snapshot file {path} is unreadable: {exc}") from exc

    def compare_and_add(self, report: TableReport, t: Thresholds, now: datetime) -> None:
        if report.table_size_bytes is None or not report.table_id:
            return
        series = self.data.setdefault(report.full_name, [])
        # Match on table id first so that renames keep their history.
        matches = [s for items in self.data.values() for s in items
                   if s["table_id"] == report.table_id]
        if matches:
            previous = max(matches, key=lambda s: s["timestamp"])
            delta = report.table_size_bytes - previous["size_bytes"]
            pct = 100 * delta / previous["size_bytes"] if previous["size_bytes"] else None
            fast = pct is not None and pct >= t.growth_warning_pct and delta >= t.growth_min_bytes
            report.findings.append(Finding(
                "TABLE_GROWTH", "WARNING" if fast else "INFO", "Change since last snapshot",
                f"Size changed by {delta:+,} bytes since {previous['timestamp']}.",
                "Confirm the change matches expected data volume and retention.",
                {"previous_bytes": previous["size_bytes"],
                 "current_bytes": report.table_size_bytes, "since": previous["timestamp"]},
                "high", caveats="Two points do not establish a trend."))
            if fast and report.status in ("OK", "PARTIAL"):
                report.status = "REVIEW"
        elif series:
            report.findings.append(Finding(
                "TABLE_RECREATED", "INFO", "Table identity changed",
                "The table id differs from the stored snapshot, so growth is not compared.",
                "Confirm the table was intentionally recreated.", confidence="high"))
        series.append({"table_id": report.table_id, "timestamp": now.isoformat(),
                       "size_bytes": report.table_size_bytes, "num_files": report.num_files})
        del series[:-KEEP]

    def save(self) -> None:
        folder = os.path.dirname(os.path.abspath(self.path))
        handle, temp = tempfile.mkstemp(dir=folder, suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "tables": self.data}, out, indent=2)
        os.replace(temp, self.path)
