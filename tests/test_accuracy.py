"""Connector formats, AI reply formats and misleading results."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from demo_offline import DemoSpark, Frame

from delta_vitals import Config, HealthChecker, TableReport, cli, diagnose
from delta_vitals.adapters import SqlWarehouseAdapter
from delta_vitals.ai import explain
from delta_vitals.api import AiProvider
from delta_vitals.checks import analyze_table
from delta_vitals.checks.history import Commit, parse_history
from delta_vitals.errors import DeltaVitalsError

MIB, GIB = 1024 ** 2, 1024 ** 3
NOW = datetime(2026, 12, 26, tzinfo=timezone.utc)
DETAIL = {"format": "delta", "id": "x", "sizeInBytes": 2 * GIB, "numFiles": 8}
HISTORY = {"version": 0, "timestamp": datetime(2026, 12, 1), "operation": "OPTIMIZE"}


def as_text(value):
    return json.dumps(value)


def as_pairs(value):  # PyArrow maps
    return list(value.items()) if isinstance(value, dict) else value


class Connection:
    """A connector that encodes arrays and maps with the given function."""

    def __init__(self, encode):
        self.encode = encode

    def cursor(self):
        return Cursor(self.encode)


class Cursor:
    def __init__(self, encode):
        self.encode = encode

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def execute(self, sql, *a):
        if "information_schema" in sql:
            row = {"table_name": "t", "table_type": "MANAGED", "data_source_format": "DELTA"}
        elif "DETAIL" in sql:
            row = {**DETAIL, "partitionColumns": self.encode([]),
                   "clusteringColumns": self.encode(["a", "b"]),
                   "tableFeatures": self.encode(["clustering"]),
                   "properties": self.encode({
                       "delta.deletedFileRetentionDuration": "interval 2 days"})}
        else:
            row = {**HISTORY, "operationMetrics": self.encode({"numRemovedFiles": "5"}),
                   "operationParameters": self.encode({"zOrderBy": '["z"]', "auto": "false"})}
        self.description = [(k,) for k in row]
        self.rows = [tuple(row.values())]

    def fetchall(self):
        return self.rows


@pytest.mark.parametrize("encode", [as_text, as_pairs])
def test_connector_with_and_without_pyarrow(encode):
    report = HealthChecker(adapter=SqlWarehouseAdapter(Connection(encode))).scan("c.s")
    table = report.tables[0]
    assert table.error is None and table.partition_columns == []
    assert table.clustering_columns == ["a", "b"] and table.vacuum_retention_days == 2
    assert table.zorder_columns == ["z"]
    assert not any("history error" in u for u in table.unavailable)


def test_unreadable_text_is_an_error_not_an_empty_list():
    class Spark:
        def sql(self, query, args=None):
            return Frame([{**DETAIL, "partitionColumns": "not json"}])

    assert HealthChecker(spark=Spark()).scan_table("c.s.t").status == "ERROR"


ANSWER = {"summary": "s", "uncertainty": "u", "likely_causes": ["Many tiny writes"],
          "evidence_for_each_cause": [{"cause": "Tiny writes", "finding_codes": ["ZERO_FILES"]}],
          "recommended_checks": [], "suggested_actions": [], "risks_and_tradeoffs": []}
PARTS = [{"type": "reasoning", "summary": [{"type": "summary_text", "text": "use {json}"}]},
         {"type": "text", "text": json.dumps(ANSWER)}]


def ask(answer):
    class Spark:
        def sql(self, query, args=None):
            return Frame([{"answer": answer}])

    report = analyze_table(TableReport("t", table_size_bytes=0, num_files=0), history=[])
    return explain(report, AiProvider(Spark(), "m"))


@pytest.mark.parametrize("answer", [
    json.dumps(ANSWER), json.dumps({**ANSWER, "extra": 1}), json.dumps(PARTS), PARTS,
    "<think>maybe {this}</think> ```json\n" + json.dumps(ANSWER) + "\n``` done {ok}"])
def test_ai_reply_formats(answer):
    advice = ask(answer)
    assert advice["likely_causes"] == ["Tiny writes"] and "extra" not in advice


@pytest.mark.parametrize("answer", [
    None, "nope", "[]", json.dumps({"summary": "s"}),
    json.dumps({**ANSWER, "evidence_for_each_cause": ["not an object"]})])
def test_bad_ai_replies_are_still_rejected(answer):
    with pytest.raises(DeltaVitalsError):
        ask(answer)


@pytest.mark.parametrize("size,files,status", [
    (36 * 1024, 12, "OK"), (128 * MIB - 1, 12, "OK"), (128 * MIB, 12, "REVIEW"),
    (36 * 1024, 999, "OK"), (36 * 1024, 1000, "NEEDS_ATTENTION")])
def test_tiny_tables_are_not_flagged(size, files, status):
    report = analyze_table(TableReport("t", table_size_bytes=size, num_files=files), history=[])
    assert report.status == status


def busy(commits, **kw):
    """One commit an hour, each replacing five files."""
    history = [Commit("MERGE", NOW - timedelta(hours=i), 5000 - i, {"numRemovedFiles": 5.0})
               for i in range(commits)]
    return analyze_table(TableReport("t", table_size_bytes=8 * GIB, num_files=20),
                         history=kw.get("first", []) + history, now=NOW)


def test_busy_table_is_partial_until_enough_history_is_read():
    assert busy(100).status == "PARTIAL"
    assert busy(Config().history_limit).status == "REVIEW"
    vacuum = [Commit("VACUUM END", NOW - timedelta(hours=1), 5001)]
    assert busy(100, first=vacuum).status == "OK"


@pytest.mark.parametrize("retain_hours,hit", [(0, False), (None, True), (1000, True)])
def test_vacuum_retain_is_respected(retain_hours, hit):
    # Replaced 8 days ago; VACUUM ran 2 days ago, when that was only 6 days old.
    params = {} if retain_hours is None else {
        "specifiedRetentionMillis": str(retain_hours * 3_600_000)}
    history = parse_history([
        {"operation": "VACUUM END", "version": 3, "timestamp": NOW - timedelta(days=2)},
        {"operation": "VACUUM START", "version": 2, "timestamp": NOW - timedelta(days=2),
         "operationParameters": params},
        {"operation": "WRITE", "version": 1, "timestamp": NOW - timedelta(days=8),
         "operationMetrics": {"numRemovedFiles": "500"}}])
    report = analyze_table(TableReport("t", table_size_bytes=8 * GIB, num_files=20),
                           history=history, now=NOW)
    assert ("VACUUM_RECOMMENDED" in {f.code for f in report.findings}) is hit


def test_unreadable_retention_is_partial():
    table = TableReport("t", table_size_bytes=8 * GIB, num_files=20, vacuum_retention_days=None)
    assert analyze_table(table, history=[], now=NOW).status == "PARTIAL"


def test_only_the_cause_with_an_invented_code_is_dropped():
    evidence = [{"cause": "real", "finding_codes": ["ZERO_FILES"]},
                {"cause": "fake", "finding_codes": ["ZERO_FILES", "MADE_UP"]},
                {"cause": "none", "finding_codes": []}]
    advice = ask(json.dumps({**ANSWER, "evidence_for_each_cause": evidence}))
    assert advice["likely_causes"] == ["real"] and advice["summary"] == "s"


class Views(DemoSpark):
    """Views sort before the tables. DESCRIBE DETAIL on a view fails with `message`."""

    def __init__(self, message, has_schema=True):
        self.message, self.has_schema = message, has_schema

    def sql(self, query, args=None):
        if "information_schema" in query:
            if not self.has_schema:
                raise RuntimeError("TABLE_OR_VIEW_NOT_FOUND")
            views = [{"table_name": f"a{i}", "table_type": "MATERIALIZED_VIEW"} for i in range(5)]
            if "name" in (args or {}):
                return Frame([v for v in views if v["table_name"] == args["name"]])
            return Frame(views + super().sql(query).rows)
        if "`a1`" in query:
            raise RuntimeError(self.message)
        return super().sql(query, args)


@pytest.mark.parametrize("message,has_schema", [
    ("some other wording", True),
    ("[EXPECT_TABLE_NOT_VIEW.NO_ALTERNATIVE] 'DESCRIBE DETAIL' expects a table", False)])
def test_diagnose_on_a_view_is_skipped(message, has_schema):
    result = diagnose("main.sales.a1", spark=Views(message, has_schema))
    assert result["status"] == "SKIPPED" and "view" in result["error"]
    assert "Skipped: 1 | Errors: 0" in repr(result) and "SKIPPED main.sales.a1" in repr(result)


def test_real_errors_are_not_skipped():
    result = diagnose("main.sales.payroll", spark=Views("x"))
    assert result["status"] == "ERROR" and result["error_kind"] == "permission_denied"


def test_views_do_not_use_up_max_tables():
    report = HealthChecker(spark=Views("x"), config=Config(max_tables=4)).scan("main.sales")
    assert len(report.tables) == 4 and report.tables_truncated == 0
    assert report.tables_skipped == 6 and report.tables_discovered == 10


def test_suggested_sql_is_in_every_report_format():
    report = HealthChecker(spark=DemoSpark()).scan("main.sales")
    for text in (report.to_text(), report.to_html(), report.to_json()):
        assert "OPTIMIZE `main`.`sales`.`orders`;" in text
    assert repr(diagnose("main.sales", spark=DemoSpark())).count(
        "OPTIMIZE `main`.`sales`.`orders`;") == 1
    report.tables[0].suggested_sql = [{"sql": "<b>x\x1b", "note": "<i>"}]
    assert "<b>x" not in report.to_html() and "\x1b" not in report.to_text()


def test_single_table_reports_the_real_mode(monkeypatch, capsys):
    from delta_vitals import checker
    monkeypatch.setattr(checker, "make_sql_adapter",
                        lambda timeout: SqlWarehouseAdapter(Connection(as_text)))
    monkeypatch.setattr(SqlWarehouseAdapter, "close", lambda self: None)
    assert "Mode: sql" in repr(diagnose("c.s.t", connection="sql"))
    assert "Mode: spark" in repr(diagnose("main.sales.events", spark=DemoSpark()))
    assert cli.main(["scan", "--table", "c.s.t"]) == 0
    out = capsys.readouterr().out
    assert "Mode: sql" in out and "Suggested SQL" in out  # its retention is 2 days
