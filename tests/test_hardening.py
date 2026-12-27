"""Regression tests for security and robustness fixes."""
import json
import sys
import threading
import types
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from demo_offline import DemoSpark, Frame

from delta_vitals import Config, HealthChecker, Thresholds, diagnose
from delta_vitals.adapters import SparkAdapter
from delta_vitals.adapters.sql import clean_host
from delta_vitals.ai import DatabricksServingProvider
from delta_vitals.checks.history import parse_history
from delta_vitals.cli import main
from delta_vitals.errors import ConfigError, DeltaVitalsError, classify, is_transient, redact


class OneBadTable(DemoSpark):
    """`orders` returns the given DESCRIBE DETAIL overrides; the rest are normal."""

    def __init__(self, **detail):
        self.detail = detail

    def sql(self, query, args=None):
        if query.startswith("DESCRIBE DETAIL") and "orders" in query:
            return Frame([{"format": "delta", "sizeInBytes": 1, "numFiles": 1, **self.detail}])
        return super().sql(query, args)


def test_huge_retention_does_not_abort_the_scan():
    spark = OneBadTable(properties={
        "delta.deletedFileRetentionDuration": "interval 99999999 days"})
    report = HealthChecker(spark=spark).scan("main.sales")
    orders = next(t for t in report.tables if t.full_name.endswith("orders"))
    assert orders.status != "ERROR" and len(report.tables) == 4


def test_unexpected_check_failure_is_limited_to_one_table(monkeypatch):
    from delta_vitals import checker
    real = checker.analyze_table

    def broken(report, **kw):
        if report.full_name.endswith("orders"):
            raise KeyError("boom")
        return real(report, **kw)

    monkeypatch.setattr(checker, "analyze_table", broken)
    report = HealthChecker(spark=DemoSpark()).scan("main.sales")
    by_name = {t.full_name.split(".")[-1]: t.status for t in report.tables}
    assert by_name["orders"] == "ERROR" and by_name["customers"] != "ERROR"


def test_non_finite_metrics_are_dropped():
    row = {"operation": "WRITE", "operationMetrics": {"a": "NaN", "b": "Infinity", "c": "1"}}
    assert parse_history([row])[0].metrics == {"c": 1.0}


@pytest.mark.parametrize("secret,text", [
    ("s3cr3t", '{"access_token": "s3cr3t"}'), ("s3cr3t", "{'client_secret': 's3cr3t'}"),
    ("hunter2", "https://user:hunter2@host/x"), ("tail/+x==", "Bearer abc.tail/+x=="),
    ("dXNlcjpw", "Authorization: Basic dXNlcjpw")])
def test_more_secret_shapes_are_redacted(secret, text):
    assert secret not in redact(text)


def test_status_codes_only_match_whole_numbers():
    assert not is_transient(RuntimeError("bad column in table_5031, id 14290"))
    assert is_transient(RuntimeError("HTTP 503")) and is_transient(RuntimeError("HTTP 429:"))
    assert classify(RuntimeError("row 84031")) == "unknown"
    assert classify(RuntimeError("Error 403")) == "permission_denied"


@pytest.mark.parametrize("sql", ["SELECT '`'; DROP TABLE x --`", "SELECT 1 `a; DROP TABLE x",
                                 "SELECT 1 /* x */", "SELECT 1 -- x"])
def test_guard_cannot_be_bypassed_with_quotes(sql):
    with pytest.raises(RuntimeError, match="Blocked"):
        SparkAdapter(None).query(sql)


def test_guard_allows_odd_identifiers():
    from delta_vitals.identifiers import qualified
    name = qualified("a", "b;'--", "c`d")
    assert SparkAdapter(DemoSpark())._check(f"DESCRIBE DETAIL {name}") is None


def test_ai_text_cannot_inject_terminal_sequences():
    answer = {"summary": "hi\x1b[2Jthere", "likely_causes": [], "evidence_for_each_cause": [],
              "recommended_checks": ["a\x1b]0;x\x07"], "suggested_actions": [],
              "risks_and_tradeoffs": [], "uncertainty": "low\x1b[0m"}

    class Spark(DemoSpark):
        def sql(self, query, args=None):
            if "ai_gen" in query:
                return Frame([{"answer": json.dumps(answer)}])
            return super().sql(query, args)

    text = repr(diagnose("main.sales.events", spark=Spark(), ai=True))
    assert "there" in text and "\x1b" not in text and "\x07" not in text


@pytest.mark.parametrize("host,endpoint", [
    ("http://x.com", "m"), ("x.com/evil", "m"), ("user@x.com", "m"), ("x.com", "../../api"),
    ("x.com", "m?x=1"), ("", "m"), ("x.com", ""), ("x.com", "..")])
def test_serving_provider_rejects_bad_targets(host, endpoint):
    with pytest.raises(ValueError):
        DatabricksServingProvider(host, endpoint, "t")


def test_serving_provider_does_not_forward_the_token_on_redirect():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(302)
            self.send_header("Location", "/stolen")
            self.end_headers()

        def do_GET(self):
            seen.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    try:
        provider = DatabricksServingProvider("x.com", "m", "sekret", timeout=5)
        provider.url = f"http://127.0.0.1:{server.server_port}/"
        with pytest.raises(DeltaVitalsError):
            provider.complete("s", "p")
    finally:
        server.shutdown()
        server.server_close()
    assert seen == []
    assert urllib.request.urlopen  # the global opener is left alone


def test_host_is_normalised():
    assert clean_host(" https://adb-1.2.azuredatabricks.net/ ") == "adb-1.2.azuredatabricks.net"
    for bad in ("http://x.com", "x.com/path", "x.com?a=b", "a b"):
        with pytest.raises(ConfigError):
            clean_host(bad)


@pytest.mark.parametrize("make", [
    lambda: Config(max_tables="5"), lambda: Config(history_limit=1.5),
    lambda: Config(max_workers=True), lambda: Config(backoff_seconds=-1),
    lambda: Config(statement_timeout_seconds=-1), lambda: Thresholds(small_file_bytes="16"),
    lambda: Thresholds(churn_window_hours=float("inf")), lambda: Thresholds(min_file_count=-1)])
def test_bad_settings_fail_early(make):
    with pytest.raises(ValueError):
        make()


@pytest.mark.parametrize("text", ["[]", '{"thresholds": []}', "not json"])
def test_bad_config_file(tmp_path, text):
    path = tmp_path / "c.json"
    path.write_text(text)
    with pytest.raises(ConfigError):
        Config.from_file(str(path))


@pytest.mark.parametrize("text", ["[]", '{"tables": []}', '{"tables": {"a": [{"x": 1}]}}'])
def test_malformed_snapshot_is_refused_and_kept(tmp_path, text):
    path = tmp_path / "s.json"
    path.write_text(text)
    with pytest.raises(ConfigError):
        HealthChecker(spark=DemoSpark(), snapshot_path=str(path)).scan("main.sales")
    assert path.read_text() == text


def test_missing_folders_fail_before_the_scan(tmp_path, capsys):
    class NoSpark:
        def sql(self, *a, **k):
            raise AssertionError("scanned")

    missing = str(tmp_path / "nope" / "f.json")
    for run in (lambda c: c.scan("main.sales"), lambda c: c.scan_table("main.sales.x")):
        with pytest.raises(ConfigError):
            run(HealthChecker(spark=NoSpark(), snapshot_path=missing))
    assert main(["scan", "--schema", "a.b", "--output", missing]) == 1
    assert "does not exist" in capsys.readouterr().err


def test_failed_snapshot_save_leaves_no_temp_file(tmp_path):
    from delta_vitals.snapshots import SnapshotStore
    store = SnapshotStore(str(tmp_path / "s.json"))
    store.data = {"a": [object()]}  # type: ignore[list-item]
    with pytest.raises(TypeError):
        store.save()
    assert list(tmp_path.iterdir()) == []


def fake_pyspark(monkeypatch, get_session):
    session = type("SparkSession", (), {"getActiveSession": staticmethod(get_session)})
    module = types.ModuleType("pyspark.sql")
    module.SparkSession = session  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pyspark", types.ModuleType("pyspark"))
    monkeypatch.setitem(sys.modules, "pyspark.sql", module)


def test_checker_finds_the_active_session(monkeypatch):
    fake_pyspark(monkeypatch, DemoSpark)
    assert HealthChecker().scan("main.sales").execution_mode == "spark"
    assert HealthChecker(connection="spark").scan("main.sales").tables
    assert diagnose("main.sales")["tables"]
    mine = DemoSpark()
    assert HealthChecker(spark=mine)._spark is mine
    assert HealthChecker(connection="sql")._spark is None


def _fails():
    raise RuntimeError("no session support")


@pytest.mark.parametrize("get_session", [lambda: None, _fails])
def test_checker_without_a_session_uses_sql(monkeypatch, get_session):
    fake_pyspark(monkeypatch, get_session)
    monkeypatch.delenv("DATABRICKS_SERVER_HOSTNAME", raising=False)
    with pytest.raises(ConfigError, match="Missing environment"):
        HealthChecker().scan("main.sales")
    with pytest.raises(ValueError, match="No active Spark session"):
        HealthChecker(connection="spark")
