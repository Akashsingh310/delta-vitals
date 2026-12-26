"""Read-only tests against a real SQL Warehouse. Skipped unless configured."""
import os

import pytest

from delta_vitals import HealthChecker

SCHEMA = os.getenv("DELTA_VITALS_IT_SCHEMA")
pytestmark = pytest.mark.skipif(not SCHEMA, reason="set DELTA_VITALS_IT_SCHEMA and DATABRICKS_*")


def test_scan_real_schema():
    with HealthChecker(connection="sql") as checker:
        report = checker.scan(SCHEMA)
    assert report.tables_discovered > 0
    assert any(t.status != "ERROR" for t in report.tables)
    assert not any("history error" in u for t in report.tables for u in t.unavailable)


def test_missing_table_is_reported():
    with HealthChecker(connection="sql") as checker:
        assert checker.scan_table(f"{SCHEMA}.delta_vitals_missing_table").status == "ERROR"
