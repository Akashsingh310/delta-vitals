"""Thresholds and scan settings. All thresholds can be overridden."""
import json
import math
from dataclasses import dataclass, field, fields
from numbers import Integral, Real

from .errors import ConfigError

MIB = 1024 ** 2
GIB = 1024 ** 3
TIB = 1024 ** 4


@dataclass
class Thresholds:
    small_file_bytes: int = 16 * MIB
    min_file_count: int = 10
    small_file_min_table_bytes: int = 128 * MIB  # ignored from severe_file_count files up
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

    def __post_init__(self):
        for f in fields(self):
            _number(f.name, getattr(self, f.name), Real)


@dataclass
class Config:
    thresholds: Thresholds = field(default_factory=Thresholds)
    max_tables: int = 500
    history_limit: int = 1000  # commits read per table; covers 7 days at ~140 commits a day
    max_workers: int = 1  # 1 disables concurrency; only used in Spark mode
    retries: int = 2
    backoff_seconds: float = 1.0
    statement_timeout_seconds: int = 120

    def __post_init__(self):
        for name in ("max_tables", "history_limit", "max_workers", "retries",
                     "statement_timeout_seconds"):
            _number(name, getattr(self, name), Integral)
        _number("backoff_seconds", self.backoff_seconds, Real)
        if min(self.max_tables, self.history_limit, self.max_workers) < 1:
            raise ValueError("max_tables, history_limit and max_workers must be >= 1")

    @classmethod
    def from_file(cls, path: str) -> "Config":
        with open(path, encoding="utf-8") as handle:
            try:
                data = json.load(handle)
            except ValueError as exc:
                raise ConfigError(f"Config file {path} is not valid JSON: {exc}") from exc
        raw = data.pop("thresholds", {}) if isinstance(data, dict) else None
        if not isinstance(raw, dict):
            raise ConfigError("The config file and its thresholds must be JSON objects")
        _check(cls, data)
        _check(Thresholds, raw)
        return cls(thresholds=Thresholds(**raw), **data)


def _number(name, value, kind):
    if isinstance(value, bool) or not isinstance(value, kind) or not (
            math.isfinite(value) and value >= 0):
        expected = "a whole number" if kind is Integral else "a number"
        raise ValueError(f"{name} must be {expected} >= 0, got {value!r}")


def _check(kind, data):
    unknown = set(data) - {f.name for f in fields(kind)}
    if unknown:
        raise ConfigError(f"Unknown config keys: {', '.join(sorted(unknown))}")
