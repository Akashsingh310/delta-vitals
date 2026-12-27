from delta_vitals.analyzer import analyze_table
from delta_vitals.models import TableReport


def test_small_file_signal():
    report = TableReport(full_name="main.sales.orders",
                         table_size_bytes=200 * 1024 * 1024, num_files=20)
    result = analyze_table(report)
    assert result.status == "REVIEW"
    assert any(x.code == "SMALL_FILE_SIGNAL" for x in result.findings)


def test_unpartitioned_not_a_problem():
    report = TableReport(full_name="main.sales.customers",
                         table_size_bytes=2 * 1024**3, num_files=20)
    result = analyze_table(report)
    finding = next(x for x in result.findings if x.code == "UNPARTITIONED_TABLE")
    assert finding.severity == "INFO"


def test_error_report():
    report = TableReport(full_name="main.sales.bad", status="ERROR", error="permission denied")
    assert analyze_table(report).status == "ERROR"
