"""Thresholds and scan settings. All thresholds are heuristics and can be overridden."""
import json
from dataclasses import dataclass, field, fields

MIB = 1024 ** 2
GIB = 1024 ** 3
TIB = 1024 ** 4


@dataclass
class Thresholds:
    small_file_bytes: int = 16 * MIB
    min_file_count: int = 10
    severe_file_bytes: int = 4 * MIB
    severe_file_count: int = 1000
    partition_min_table_bytes: int = TIB
    churn_window_hours: int = 24
    churn_min_commits: int = 24
    small_write_bytes: int = 16 * MIB
    merge_copy_ratio: float = 10.0
    merge_min_commits: int = 3
    vacuum_min_removed_files: int = 100
    vacuum_min_removed_ratio: float = 0.2  # removed files / current files
    clustering_max_unoptimized_writes: int = 24
    clustering_candidate_bytes: int = 100 * GIB
    growth_warning_pct: float = 50.0
    growth_min_bytes: int = GIB


@dataclass
class Config:
    thresholds: Thresholds = field(default_factory=Thresholds)
    max_tables: int = 500
    history_limit: int = 100
    max_workers: int = 1  # 1 disables concurrency; only used in Spark mode
    retries: int = 2
    backoff_seconds: float = 1.0
    statement_timeout_seconds: int = 120

    def __post_init__(self):
        if min(self.max_tables, self.history_limit, self.max_workers) < 1 or self.retries < 0:
            raise ValueError("max_tables, history_limit, max_workers must be >= 1; retries >= 0")

    @classmethod
    def from_file(cls, path: str) -> "Config":
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        raw = data.pop("thresholds", {})
        _check(cls, data)
        _check(Thresholds, raw)
        return cls(thresholds=Thresholds(**raw), **data)


def _check(kind, data):
    from .errors import ConfigError
    unknown = set(data) - {f.name for f in fields(kind)}
    if unknown:
        raise ConfigError(f"Unknown config keys: {', '.join(sorted(unknown))}")
