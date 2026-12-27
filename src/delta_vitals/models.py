"""Report models. The JSON layout is versioned by SCHEMA_VERSION."""
import json
import os
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from .errors import ConfigError
from .version import __version__

SCHEMA_VERSION = "1.0"


@dataclass
class Finding:
    code: str
    severity: str  # INFO | WARNING | HIGH
    title: str
    explanation: str
    recommendation: str
    evidence: Dict[str, Any] = field(default_factory=dict)
    confidence: str = "medium"  # low | medium | high
    caveats: str = ""
    investigate: str = ""
    risk: str = ""


@dataclass
class TableReport:
    full_name: str
    format: str = "unknown"
    table_size_bytes: Optional[int] = None
    num_files: Optional[int] = None
    average_file_size_bytes: Optional[float] = None
    partition_columns: List[str] = field(default_factory=list)
    clustering_columns: List[str] = field(default_factory=list)
    liquid_clustering: str = "unknown"  # yes | no | enabled_no_keys | unknown
    zorder_columns: List[str] = field(default_factory=list)
    last_zorder: Optional[str] = None
    last_optimize: Optional[Dict[str, Any]] = None  # timestamp, version, auto
    last_vacuum: Optional[str] = None
    vacuum_retention_days: Optional[float] = 7.0  # None when the setting could not be read
    deletion_vectors: Optional[bool] = None  # None when properties were not returned
    commits_inspected: Optional[int] = None  # None when history was not available
    table_id: Optional[str] = None
    file_distribution: Optional[Dict[str, Any]] = None
    findings: List[Finding] = field(default_factory=list)
    unavailable: List[str] = field(default_factory=list)
    suggested_sql: List[Dict[str, str]] = field(default_factory=list)  # sql, note; never executed
    status: str = "NOT_ASSESSED"
    error: Optional[str] = None
    error_kind: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ScanReport:
    target: str
    execution_mode: str
    tables_scanned: int
    tables_skipped: int
    tables: List[TableReport]
    skipped: List[Dict[str, str]] = field(default_factory=list)
    tables_discovered: int = 0
    tables_truncated: int = 0
    duration_seconds: float = 0.0
    generated_at: str = ""
    tool_version: str = __version__
    schema_version: str = SCHEMA_VERSION

    @classmethod
    def for_table(cls, table: TableReport, mode: str, generated_at: str = "") -> "ScanReport":
        """Wrap the result of scan_table()."""
        skipped = table.status == "SKIPPED"
        return cls(
            target=table.full_name, execution_mode=mode,
            tables_scanned=int(table.status not in ("ERROR", "SKIPPED")),
            tables_skipped=int(skipped), tables=[] if skipped else [table],
            skipped=[{"table": table.full_name, "reason": table.error or ""}] if skipped else [],
            tables_discovered=1, generated_at=generated_at)

    def summary(self) -> Dict[str, Any]:
        return {
            "by_status": dict(Counter(t.status for t in self.tables)),
            "permission_errors": sum(t.error_kind == "permission_denied" for t in self.tables),
            "errors": sum(t.status == "ERROR" for t in self.tables),
        }

    def to_dict(self) -> Dict[str, Any]:
        return {**asdict(self), "summary": self.summary()}

    def to_json(self, path: Optional[str] = None) -> str:
        return _write(json.dumps(self.to_dict(), indent=2, default=str), path)

    def to_html(self, path: Optional[str] = None) -> str:
        from .renderers.html import render
        return _write(render(self), path)

    def to_text(self) -> str:
        from .renderers.text import render
        return render(self)

    def show(self) -> None:
        print(self.to_text())


def check_folder(path: str) -> None:
    """Fail before a long scan instead of losing its result at the end."""
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        raise ConfigError(f"Output folder does not exist: {folder}")


def _write(content: str, path: Optional[str]) -> str:
    if path:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
    return content
