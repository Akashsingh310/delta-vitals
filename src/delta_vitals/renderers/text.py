from .common import metrics, ordered


def _clean(value) -> str:
    # Stop object names from injecting terminal control sequences.
    return "".join(c if c.isprintable() else "?" for c in str(value))


def render(report) -> str:
    s = report.summary()
    out = ["", "DELTA-VITALS | DELTA TABLE HEALTH REPORT", "=" * 76,
           f"Target: {_clean(report.target)} | Mode: {report.execution_mode} | "
           f"{report.duration_seconds}s",
           f"Discovered: {report.tables_discovered} | Scanned: {report.tables_scanned} | "
           f"Skipped: {report.tables_skipped} | Errors: {s['errors']} "
           f"(permission: {s['permission_errors']})"]
    if report.tables_truncated:
        out.append(f"NOT SCANNED (max_tables limit): {report.tables_truncated}")
    for table in report.tables:
        out += ["-" * 76, f"{_clean(table.full_name)} [{table.status}]"]
        if table.error:
            out.append(f"  Error: {_clean(table.error)}")
            continue
        out += [f"  {label}: {_clean(value)}" for label, value in metrics(table)]
        for f in ordered(table.findings):
            out += [f"  [{f.severity}] {f.title} ({f.code}, confidence: {f.confidence})",
                    f"      {_clean(f.explanation)}", f"      Next: {f.recommendation}"]
            out += [f"      {label}: {value}" for label, value in
                    (("Investigate", f.investigate), ("Risk", f.risk), ("Caveat", f.caveats))
                    if value]
        for item in table.suggested_sql:
            out += ["  Suggested SQL (not executed):", f"      {_clean(item['sql'])}",
                    f"      Note: {item['note']}"]
        if table.unavailable:
            out.append("  Unavailable: " + "; ".join(_clean(u) for u in table.unavailable))
    for item in report.skipped:
        out.append(f"SKIPPED {_clean(item['table'])}: {_clean(item['reason'])}")
    out.append("\nRead-only scan. Findings are signals, not proof of performance problems.")
    return "\n".join(out)
