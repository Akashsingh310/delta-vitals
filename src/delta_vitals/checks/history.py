"""Normalise DESCRIBE HISTORY rows from Spark or the SQL connector."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


@dataclass
class Commit:
    operation: str
    timestamp: Optional[datetime]
    version: Optional[int] = None
    metrics: Dict[str, float] = field(default_factory=dict)


def _number(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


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
        raw = row.get("operationMetrics")
        raw = dict(raw) if raw is not None else {}  # connector may return (key, value) pairs
        metrics = {k: n for k, v in raw.items() if (n := _number(v)) is not None}
        commits.append(Commit(str(row.get("operation") or "").upper(), _time(row.get("timestamp")),
                              row.get("version"), metrics))
    return commits
