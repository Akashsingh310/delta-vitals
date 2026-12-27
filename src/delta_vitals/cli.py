import argparse
import logging
import sys

from .checker import HealthChecker
from .config import Config
from .errors import safe_message
from .models import check_folder
from .version import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="delta-vitals",
                                     description="Read-only Delta table health checks")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan", help="Scan a schema or a table")
    target = scan.add_mutually_exclusive_group(required=True)
    target.add_argument("--schema", help="catalog.schema")
    target.add_argument("--table", help="catalog.schema.table")
    scan.add_argument("--format", choices=("text", "json", "html"), default="text")
    scan.add_argument("--output", help="Write to a file (JSON unless --format is html)")
    scan.add_argument("--config", help="JSON file with thresholds and limits")
    scan.add_argument("--history", metavar="FILE", help="Snapshot file for growth tracking")
    scan.add_argument("--max-tables", type=int)
    scan.add_argument("--fail-on", choices=("review", "attention"),
                      help="Exit with code 2 if any table reaches this status")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.ERROR, format="delta-vitals: %(message)s")
    try:
        config = Config.from_file(args.config) if args.config else Config()
        if args.max_tables is not None:
            config.max_tables = args.max_tables
            config.__post_init__()
        if args.output:
            check_folder(args.output)
        with HealthChecker(connection="sql", config=config,
                           snapshot_path=args.history) as checker:
            if args.schema:
                report = checker.scan(args.schema)
            else:
                report = _wrap(args.table, checker.scan_table(args.table))
        if args.format == "text":
            report.show()
            if args.output:
                report.to_json(args.output)
        else:
            content = getattr(report, f"to_{args.format}")(args.output)
            if not args.output:
                print(content)
        statuses = {t.status for t in report.tables}
        if "ERROR" in statuses:
            return 1
        bad = {"review": {"REVIEW", "NEEDS_ATTENTION"}, "attention": {"NEEDS_ATTENTION"}}
        return 2 if args.fail_on and statuses & bad[args.fail_on] else 0
    except Exception as exc:
        print(f"delta-vitals: {safe_message(exc)}", file=sys.stderr)
        return 1


def _wrap(target, table):
    from .models import ScanReport
    skipped = table.status == "SKIPPED"
    return ScanReport(
        target=target, execution_mode="sql",
        tables_scanned=int(table.status not in ("ERROR", "SKIPPED")),
        tables_skipped=int(skipped), tables=[] if skipped else [table],
        skipped=[{"table": target, "reason": table.error}] if skipped else [],
        tables_discovered=1)


if __name__ == "__main__":
    raise SystemExit(main())
