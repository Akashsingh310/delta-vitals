"""Optional growth tracking in a local JSON file chosen by the user."""
import json
import os
import tempfile
from datetime import datetime
from typing import Dict, List

from .config import Thresholds
from .errors import ConfigError
from .models import Finding, TableReport, check_folder

KEEP = 50


class SnapshotStore:
    def __init__(self, path: str):
        self.path = path
        self.data: Dict[str, List[dict]] = {}
        check_folder(path)
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as handle:
                    data = json.load(handle)["tables"]
                if not _valid(data):
                    raise ValueError("unexpected layout")
                self.data = data
            except (ValueError, KeyError, TypeError, OSError) as exc:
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
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump({"version": 1, "tables": self.data}, out, indent=2)
            os.replace(temp, self.path)
        except BaseException:
            os.unlink(temp)
            raise


def _valid(data) -> bool:
    return isinstance(data, dict) and all(
        isinstance(series, list) and all(
            isinstance(s, dict) and isinstance(s.get("table_id"), str)
            and isinstance(s.get("timestamp"), str)
            and isinstance(s.get("size_bytes"), (int, float)) for s in series)
        for series in data.values())
