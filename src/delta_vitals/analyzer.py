"""Backward-compatible import path; rules live in delta_vitals.checks."""
from .checks.rules import DEFAULT_MIN_FILE_COUNT, DEFAULT_SMALL_FILE_BYTES, analyze_table

__all__ = ["analyze_table", "DEFAULT_SMALL_FILE_BYTES", "DEFAULT_MIN_FILE_COUNT"]
