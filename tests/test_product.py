import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from delta_vitals import Config, HealthChecker, Thresholds
from delta_vitals.adapters import SparkAdapter, SqlWarehouseAdapter, make_sql_adapter
from delta_vitals.ai import build_payload, explain
from delta_vitals.checks import analyze_table
from delta_vitals.checks.history import Commit, parse_history
from delta_vitals.cli import main
from delta_vitals.errors import ConfigError, DeltaVitalsError, redact
from delta_vitals.identifiers import parse, qualified
from delta_vitals.models import TableReport
from delta_vitals.renderers.common import metrics
from delta_vitals.retry import with_retry

sys.path.insert(0, str(Path(__file__).parents[1] / "examples"))
from demo_offline import DemoSpark, Frame  # noqa: E402

MIB, GIB, TIB = 1024 ** 2, 1024 ** 3, 1024 ** 4
NOW = datetime(2026, 12, 26, tzinfo=timezone.utc)


def table(size=GIB, files=8, **kw):
    return TableReport("c.s.t", table_size_bytes=size, num_files=files, **kw)


def codes(report):
    return {f.code for f in report.findings}


@pytest.mark.parametrize("files,size,hit", [
    (10, 10 * 16 * MIB - 1, True), (10, 10 * 16 * MIB, False), (9, 9 * MIB, False)])
def test_small_file_boundaries(files, size, hit):
    assert ("SMALL_FILE_SIGNAL" in codes(analyze_table(table(size, files), history=[]))) is hit


def test_severe_small_files_are_high():
    assert analyze_table(table(1000 * MIB, 1000), history=[]).status == "NEEDS_ATTENTION"


def test_zero_files_and_missing_metadata():
    assert "ZERO_FILES" in codes(analyze_table(table(0, 0), history=[]))
    assert analyze_table(table(None, None), history=[]).status == "PARTIAL"


def test_missing_history_is_never_ok():
    assert analyze_table(table()).status == "PARTIAL"


def test_partition_threshold():
    small = analyze_table(table(TIB - 1, 8, partition_columns=["d"]), history=[])
    large = analyze_table(table(TIB, 8, partition_columns=["d"]), history=[])
    assert "PARTITIONED_SMALL_TABLE" in codes(small)
    assert "PARTITIONING_REVIEW" in codes(large)


@pytest.mark.parametrize("count,hit", [(23, False), (24, True)])
def test_small_write_boundary(count, hit):
    history = [Commit("WRITE", NOW - timedelta(minutes=i), metrics={"numOutputBytes": 1})
               for i in range(count)]
    report = analyze_table(table(), history=history, now=NOW)
    assert ("FREQUENT_SMALL_WRITES" in codes(report)) is hit


def test_old_writes_and_few_merges_are_ignored():
    old = [Commit("WRITE", NOW - timedelta(days=9), metrics={"numOutputBytes": 1})] * 50
    merges = [Commit("MERGE", NOW, metrics={"numTargetRowsCopied": 1e6})] * 2
    report = analyze_table(table(), history=old + merges, now=NOW)
    assert not {"FREQUENT_SMALL_WRITES", "MERGE_REWRITE_AMPLIFICATION"} & codes(report)


def test_history_accepts_pairs_and_bad_values():
    commit = parse_history([{"operation": "merge", "timestamp": "2026-12-01T00:00:00Z",
                             "operationMetrics": [("a", "1"), ("b", "x")]}])[0]
    assert commit.metrics == {"a": 1.0} and commit.operation == "MERGE"


def test_identifiers():
    assert parse("main.`a.b`.`c``d`", 3) == ["main", "a.b", "c`d"]
    assert qualified("x`; DROP TABLE y") == "`x``; DROP TABLE y`"
    for bad in ("a.b", "a..c", "a.`b.c", "a.b`x`.c"):
        with pytest.raises(ValueError):
            parse(bad, 3)


@pytest.mark.parametrize("sql", ["DROP TABLE x", "OPTIMIZE x", "VACUUM x",
                                 "SELECT 1; DELETE FROM x"])
def test_writes_are_blocked(sql):
    with pytest.raises(RuntimeError):
        SparkAdapter(None).query(sql)


def test_end_to_end_partial_failure_views_and_schema():
    report = HealthChecker(spark=DemoSpark()).scan("main.sales")
    by_name = {t.full_name.split(".")[-1]: t for t in report.tables}
    assert by_name["payroll"].error_kind == "permission_denied"
    assert report.tables_scanned == 3 and report.tables_skipped == 1
    assert by_name["customers"].file_distribution["p50FileSize"] == 128 * MIB
    assert "FREQUENT_SMALL_WRITES" in codes(by_name["events"])
    assert "MERGE_REWRITE_AMPLIFICATION" in codes(by_name["orders"])
    data = json.loads(report.to_json())
    jsonschema = pytest.importorskip("jsonschema")
    import delta_vitals
    schema = Path(delta_vitals.__file__).parent / "schemas/report.schema.json"
    jsonschema.validate(data, json.loads(schema.read_text()))


def test_max_tables_and_concurrency():
    config = Config(max_tables=2, max_workers=4)
    report = HealthChecker(spark=DemoSpark(), config=config).scan("main.sales")
    assert report.tables_truncated == 3 and len(report.tables) == 2


def test_fallback_to_show_tables_and_non_delta():
    class Hive:
        def sql(self, query, args=None):
            if "information_schema" in query:
                raise RuntimeError("TABLE_OR_VIEW_NOT_FOUND")
            if query.startswith("SHOW TABLES"):
                return Frame([{"tableName": "p"}, {"tableName": "v"}])
            if query.startswith("SHOW VIEWS"):
                return Frame([{"viewName": "v"}])
            return Frame([{"format": "parquet"}])

    checker = HealthChecker(spark=Hive())
    assert checker.scan("hive_metastore.s").tables_skipped == 2
    assert checker.scan_table("hive_metastore.s.p").status == "SKIPPED"


def test_sql_adapter_params():
    seen = []

    class Cursor:
        description = [("table_name",)]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def execute(self, *a):
            seen.append(a)

        def fetchall(self):
            return [("t",)]

    class Connection:
        def cursor(self):
            return Cursor()

    assert SqlWarehouseAdapter(Connection()).list_tables("c", "s'x")[0].name == "t"
    assert seen[0][1] == {"schema": "s'x"} and "s'x" not in seen[0][0]


def test_retry_only_transient():
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise TimeoutError("timed out")
        return "ok"

    assert with_retry(flaky, 2, 0, sleep=lambda s: None) == "ok"
    with pytest.raises(ValueError):
        with_retry(lambda: (_ for _ in ()).throw(ValueError("bad")), 5, 0)


def test_redaction():
    text = redact("token=abc123 Bearer xyz.q dapi0123456789abcdef0123 client_secret: s3cr3t")
    for secret in ("abc123", "xyz.q", "dapi0123", "s3cr3t"):
        assert secret not in text


def test_missing_env(monkeypatch, capsys):
    for key in ("DATABRICKS_SERVER_HOSTNAME", "DATABRICKS_HTTP_PATH", "DATABRICKS_TOKEN",
                "DATABRICKS_CLIENT_ID", "DATABRICKS_CLIENT_SECRET"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ConfigError):
        make_sql_adapter()
    assert main(["scan", "--schema", "a.b"]) == 1
    assert "Missing environment" in capsys.readouterr().err


def test_snapshots_growth_and_recreation(tmp_path):
    path = str(tmp_path / "s.json")
    spark = DemoSpark()
    checker = HealthChecker(spark=spark, snapshot_path=path)
    checker.scan_table("main.sales.customers")
    spark.tables = {**spark.tables, "customers": (4 * GIB, 32, [])}
    grown = checker.scan_table("main.sales.customers")
    assert "TABLE_GROWTH" in codes(grown) and grown.status == "REVIEW"
    Path(path).write_text("not json")
    with pytest.raises(ConfigError):
        checker.scan_table("main.sales.customers")


def test_config_rejects_unknown_keys(tmp_path):
    path = tmp_path / "c.json"
    path.write_text('{"thresholds": {"typo": 1}}')
    with pytest.raises(ConfigError):
        Config.from_file(str(path))
    assert Thresholds().small_file_bytes == 16 * MIB


def test_html_escapes():
    report = HealthChecker(spark=DemoSpark()).scan("main.sales")
    report.tables[0].full_name = "<script>x</script>"
    assert "<script>x" not in report.to_html()


class Provider:
    def __init__(self, out):
        self.out = out

    def complete(self, system, prompt):
        return self.out


def answer(code):
    return json.dumps({
        "summary": "s", "uncertainty": "u", "likely_causes": ["c"],
        "evidence_for_each_cause": [{"cause": "c", "finding_codes": [code]}],
        "recommended_checks": [], "suggested_actions": [], "risks_and_tradeoffs": []})


def test_ai_validation_and_privacy():
    report = analyze_table(table(TIB - 1, partition_columns=["secret_col"]), history=[])
    assert explain(report, Provider(answer("PARTITIONED_SMALL_TABLE")))["summary"] == "s"
    assert "secret_col" not in json.dumps(build_payload(report))
    for bad in ("not json", answer("MADE_UP"), "{}"):
        with pytest.raises(DeltaVitalsError):
            explain(report, Provider(bad))


def layout(detail, history):
    class Spark:
        def sql(self, query, args=None):
            if query.startswith("DESCRIBE DETAIL"):
                return Frame([{"format": "delta", "sizeInBytes": GIB, "numFiles": 8, **detail}])
            if history is None:
                raise PermissionError("no history")
            return Frame(history)

    report = HealthChecker(spark=Spark()).scan_table("c.s.t")
    return report, dict(metrics(report))


@pytest.mark.parametrize("detail,expected", [
    ({"clusteringColumns": ["a", "b"]}, "Yes (a, b)"),
    ({"clusteringColumns": []}, "No"),
    ({"clusteringColumns": [], "tableFeatures": ["clustering"]}, "Enabled, but no"),
    ({}, "unknown")])
def test_liquid_clustering_line(detail, expected):
    assert layout(detail, [])[1]["Liquid clustering"].startswith(expected)


def test_zorder_and_optimize_lines():
    def optimize(day, **params):
        return {"operation": "OPTIMIZE", "timestamp": f"2026-12-{day}T00:00:00Z",
                "operationParameters": params}

    # Newest first: a later OPTIMIZE without Z-order must not hide the Z-order run.
    report, rows = layout({}, [optimize(20, zOrderBy="[]", auto="true"),
                               optimize(10, zOrderBy='["secret_a","secret_b"]', auto="false")])
    assert rows["Last OPTIMIZE"] == "2026-12-20T00:00:00+00:00 (auto compaction)"
    assert rows["Z-order"] == "Yes (secret_a, secret_b), last run 2026-12-10T00:00:00+00:00"
    assert "secret_a" not in json.dumps(build_payload(report))


def test_missing_maintenance_is_not_confused_with_missing_history():
    rows = layout({}, [{"operation": "WRITE"}])[1]
    assert rows["Z-order"] == rows["Last OPTIMIZE"] == "Not found in the last 1 commits"
    rows = layout({}, None)[1]
    assert rows["Z-order"].startswith("unknown") and rows["Last OPTIMIZE"].startswith("unknown")


def commit(op, days, version=0, failed=False, **metrics):
    return Commit(op, NOW - timedelta(days=days), version, metrics, failed=failed)


@pytest.mark.parametrize("files,current,days,hit", [
    (100, 8, 7, True), (99, 8, 7, False), (100, 8, 6.9, False),
    (200, 1000, 7, True), (199, 1000, 7, False)])
def test_vacuum_boundaries(files, current, days, hit):
    for key in ("numRemovedFiles", "numTargetFilesRemoved"):
        report = analyze_table(table(files=current), now=NOW,
                               history=[commit("MERGE", days, **{key: files})])
        assert ("VACUUM_RECOMMENDED" in codes(report)) is hit


@pytest.mark.parametrize("vacuum_days,failed,hit", [
    (10, False, False), (10, True, True), (15, False, True)])
def test_vacuum_only_counts_files_the_last_run_left(vacuum_days, failed, hit):
    # Replaced 20 days ago, so removable from day 13 before now.
    history = [commit("VACUUM END", vacuum_days, failed=failed),
               commit("WRITE", 20, numRemovedFiles=500)]
    if vacuum_days == 15:
        history.reverse()  # order must not matter for the time window
    report = analyze_table(table(), history=history, now=NOW)
    assert ("VACUUM_RECOMMENDED" in codes(report)) is hit
    assert (report.last_vacuum is None) is failed


def test_vacuum_says_when_history_is_too_short():
    def text(version):
        report = analyze_table(table(), history=[commit("WRITE", 1, version)], now=NOW)
        return " ".join(report.unavailable)

    assert "VACUUM assessment" in text(50) and "VACUUM assessment" not in text(0)


@pytest.mark.parametrize("value,days,short", [
    ("interval 30 days", 30, False), ("interval 1 week", 7, False),
    ("INTERVAL 24 HOURS", 1, True), ("interval 2 months", None, False), (None, 7, False)])
def test_retention_setting(value, days, short):
    properties = {"delta.deletedFileRetentionDuration": value} if value else {}
    report, _ = layout({"properties": properties}, [])
    assert report.vacuum_retention_days == days
    assert ("SHORT_VACUUM_RETENTION" in codes(report)) is short


@pytest.mark.parametrize("writes,auto,hit", [(23, True, False), (24, True, True),
                                           (24, False, False)])
def test_clustering_maintenance(writes, auto, hit):
    history = [Commit("OPTIMIZE", NOW, auto=auto)] + [commit("WRITE", 1)] * writes
    clustered = analyze_table(table(clustering_columns=["a"]), history=history, now=NOW)
    assert ("CLUSTERING_NOT_MAINTAINED" in codes(clustered)) is hit
    assert "CLUSTERING_NOT_MAINTAINED" not in codes(analyze_table(table(), history=history))


def test_clustering_candidate():
    def found(size, state):
        report = analyze_table(table(size, liquid_clustering=state), history=[])
        return "LIQUID_CLUSTERING_CANDIDATE" in codes(report)

    assert found(100 * GIB, "no")
    assert not found(100 * GIB - 1, "no") and not found(100 * GIB, "unknown")


@pytest.mark.parametrize("properties,hit", [
    ({}, True), ({"delta.enableDeletionVectors": "true"}, False), (None, False)])
def test_deletion_vectors(properties, hit):
    merges = [{"operation": "MERGE", "operationMetrics": {"numTargetRowsCopied": "100"}}] * 3
    assert ("DELETION_VECTORS_OFF" in codes(layout({"properties": properties}, merges)[0])) is hit
