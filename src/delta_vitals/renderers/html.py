"""Self-contained HTML report. Every dynamic value is escaped."""
import json
from html import escape

from .common import metrics, ordered

CSS = """body{font:14px/1.5 system-ui,sans-serif;margin:2rem auto;max-width:960px;padding:0 1rem;
color:#1c2430;background:#fff}details{border:1px solid #d7dde5;border-radius:8px;margin:.6rem 0;
padding:.6rem 1rem}summary{cursor:pointer;font-weight:600}td{padding:2px 14px 2px 0;
vertical-align:top}.tag{display:inline-block;border-radius:4px;padding:0 8px;font-size:12px;
margin-right:8px;background:#e8edf3;color:#1c2430}.HIGH,.NEEDS_ATTENTION,.ERROR{background:#ffd9d6}
.WARNING,.REVIEW{background:#ffedc2}.OK{background:#d5f2dc}pre{overflow:auto;font-size:12px}"""


def _e(value) -> str:
    return escape(str(value))


def _tag(value) -> str:
    return f'<span class="tag {_e(value)}">{_e(value)}</span>'


def _table(table) -> str:
    open_attr = " open" if table.status in ("NEEDS_ATTENTION", "ERROR") else ""
    out = [f"<details{open_attr}><summary>{_tag(table.status)}{_e(table.full_name)}</summary>"]
    if table.error:
        out.append(f"<p>{_e(table.error)}</p>")
    else:
        rows = "".join(f"<tr><td>{_e(k)}</td><td>{_e(v)}</td></tr>" for k, v in metrics(table))
        out.append(f"<table>{rows}</table>")
        for f in ordered(table.findings):
            out.append(f"<h4>{_tag(f.severity)}{_e(f.title)}</h4><p>{_e(f.explanation)}<br>"
                       f"<b>Next:</b> {_e(f.recommendation)}<br><small>Confidence: "
                       f"{_e(f.confidence)}. {_e(f.investigate)} {_e(f.risk)} {_e(f.caveats)}"
                       f"</small></p><pre>{_e(json.dumps(f.evidence, default=str))}</pre>")
        if table.suggested_sql:
            out.append("<h4>Suggested SQL (not executed)</h4>")
            out += [f"<pre>{_e(s['sql'])}</pre><p><small>{_e(s['note'])}</small></p>"
                    for s in table.suggested_sql]
        if table.unavailable:
            out.append(f"<p><b>Unavailable:</b> {_e('; '.join(table.unavailable))}</p>")
    return "".join(out) + "</details>"


def render(report) -> str:
    counts = " ".join(f"{_tag(k)}{v}" for k, v in report.summary()["by_status"].items())
    skipped = "".join(f"<li>{_e(s['table'])}: {_e(s['reason'])}</li>" for s in report.skipped)
    truncated = (f"<p><b>Not scanned (limit): {report.tables_truncated}</b></p>"
                 if report.tables_truncated else "")
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>delta-vitals: {_e(report.target)}</title><style>{CSS}</style></head><body>"
        f"<h1>Delta table health: {_e(report.target)}</h1>"
        f"<p>{_e(report.generated_at)} · discovered {report.tables_discovered} · scanned "
        f"{report.tables_scanned} · skipped {report.tables_skipped} · "
        f"{report.duration_seconds}s</p><p>{counts}</p>{truncated}"
        + "".join(_table(t) for t in report.tables)
        + (f"<h3>Skipped</h3><ul>{skipped}</ul>" if skipped else "")
        + "<p><small>Read-only scan. Findings are signals, not proof of performance problems."
        "</small></p></body></html>")
