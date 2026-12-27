"""Normalise DESCRIBE HISTORY rows from Spark or the SQL connector."""
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


@dataclass
class Commit:
    operation: str
    timestamp: Optional[datetime]
    version: Optional[int] = None
    metrics: Dict[str, float] = field(default_factory=dict)
    zorder_columns: List[str] = field(default_factory=list)
    auto: bool = False  # OPTIMIZE started by auto compaction
    failed: bool = False
    retain_days: Optional[float] = None  # VACUUM ... RETAIN, recorded on VACUUM START


def _number(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _decode(value: Any) -> Any:
    """Without PyArrow, the SQL connector returns arrays and maps as JSON text."""
    if not isinstance(value, str):
        return value
    return json.loads(value) if value.strip() else None


def as_list(value: Any) -> List[str]:
    value = _decode(value)
    if isinstance(value, (str, dict)):
        raise ValueError("Expected a list")
    # The connector may also return numpy arrays, so avoid truth tests.
    return [] if value is None else [str(v) for v in value]


def as_dict(value: Any) -> Dict[str, Any]:
    value = _decode(value)
    return {} if value is None else dict(value)  # may be (key, value) pairs


def _columns(value: Any) -> List[str]:
    """Column lists in operationParameters are JSON text such as '["a","b"]'."""
    try:
        return as_list(value)
    except (TypeError, ValueError):
        return []


def _time(value: Any) -> Optional[datetime]:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    # Naive values are treated as UTC.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def parse_history(rows: List[Dict[str, Any]]) -> List[Commit]:
    commits = []
    for row in rows:
        raw = as_dict(row.get("operationMetrics"))
        metrics = {k: n for k, v in raw.items() if (n := _number(v)) is not None}
        params = as_dict(row.get("operationParameters"))
        retain = _number(params.get("specifiedRetentionMillis"))
        commits.append(Commit(str(row.get("operation") or "").upper(), _time(row.get("timestamp")),
                              row.get("version"), metrics,
                              _columns(params.get("zOrderBy")),
                              str(params.get("auto")).lower() == "true",
                              str(params.get("status")).upper() == "FAILED",
                              None if retain is None else retain / 86_400_000))
    return commits
