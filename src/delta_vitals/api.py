"""One-line library entry point. Suggested SQL is returned as text and never executed."""
import re
from typing import Any, Dict, List

from .ai import explain
from .checker import HealthChecker
from .errors import safe_message
from .identifiers import parse, qualified
from .models import Finding, ScanReport, TableReport
from .renderers.text import _clean, render


class AiProvider:
    """ai_query() with your endpoint, or the built-in ai_gen() when no endpoint is given."""

    def __init__(self, spark: Any, endpoint: str = ""):
        # The endpoint goes into SQL as a literal, so allow only safe characters.
        if endpoint and not re.fullmatch(r"[A-Za-z0-9_.\-]+", endpoint):
            raise ValueError(f"Invalid endpoint name: {endpoint!r}")
        self.spark = spark
        self.call = f"ai_query('{endpoint}', :p)" if endpoint else "ai_gen(:p)"

    def complete(self, system: str, prompt: str) -> str:
        rows = self.spark.sql(f"SELECT {self.call} AS answer",
                              args={"p": system + "\n\n" + prompt}).collect()
        text = str(rows[0]["answer"])
        start, end = text.find("{"), text.rfind("}")  # drop any text around the JSON
        return text[start:end + 1] if start >= 0 else text


def _add_advice(data: Dict[str, Any], provider: AiProvider) -> None:
    if data["error"]:
        return
    known = {k: v for k, v in data.items() if k in TableReport.__dataclass_fields__}
    known["findings"] = [Finding(**f) for f in data["findings"]]
    try:
        data["ai_advice"] = explain(TableReport(**known), provider)
    except Exception as exc:  # the rule-based report must survive an AI failure
        data["ai_error"] = safe_message(exc)


def _ai_text(data: Dict[str, Any]) -> List[str]:
    if "ai_error" in data:
        return [f"\nAI explanation unavailable for {data['full_name']}: {data['ai_error']}"]
    advice = data.get("ai_advice")
    if not advice:
        return []
    out = [f"\nAI explanation for {data['full_name']} (check before acting)",
           f"  {_clean(advice['summary'])}"]
    for label, key in (("Likely causes", "likely_causes"), ("Check", "recommended_checks"),
                       ("Actions", "suggested_actions"), ("Risks", "risks_and_tradeoffs")):
        if advice[key]:
            out.append(f"  {label}:")
            out += [f"    - {_clean(item)}" for item in advice[key]]
    out.append(f"  Uncertainty: {_clean(advice['uncertainty'])}")
    return out


class Diagnosis(dict):
    """A normal dict that shows as a full report when it is the last line of a cell."""

    def __repr__(self) -> str:
        tables = self.get("tables", [self])
        reports = []
        for data in tables:
            known = {k: v for k, v in data.items() if k in TableReport.__dataclass_fields__}
            known["findings"] = [Finding(**f) for f in data["findings"]]
            reports.append(TableReport(**known))
        if "tables" in self:
            keys = ScanReport.__dataclass_fields__
            meta = {k: v for k, v in self.items() if k in keys and k != "tables"}
            report = ScanReport(tables=reports, **meta)
        else:
            report = ScanReport(self["full_name"], "spark", int(self["error"] is None), 0,
                                reports, tables_discovered=1)
        out = [render(report)]
        for data in tables:
            out += _ai_text(data)
            for item in data.get("suggested_sql", []):
                out.append(f"\nSuggested SQL (not executed):\n  {_clean(item['sql'])}\n"
                           f"  Note: {item['note']}")
        return "\n".join(out)


def suggest_sql(table: Dict[str, Any], name: str) -> List[Dict[str, str]]:
    quoted = qualified(*parse(name, 3))
    codes = {f["code"] for f in table["findings"]}
    out = []
    if codes & {"SMALL_FILE_SIGNAL", "CLUSTERING_NOT_MAINTAINED"}:
        out.append({"sql": f"OPTIMIZE {quoted};",
                    "note": "Uses compute. Check whether predictive optimization already runs."})
    if "FREQUENT_SMALL_WRITES" in codes:
        out.append({"sql": f"ALTER TABLE {quoted} SET TBLPROPERTIES "
                           "('delta.autoOptimize.optimizeWrite' = 'true');",
                    "note": "Changes a table property. Test write latency first."})
    if "VACUUM_RECOMMENDED" in codes:
        out.append({"sql": f"VACUUM {quoted} DRY RUN;",
                    "note": "Only lists files. Without DRY RUN, VACUUM deletes them permanently "
                            "and older versions can no longer be read."})
    if "SHORT_VACUUM_RETENTION" in codes:
        out.append({"sql": f"ALTER TABLE {quoted} SET TBLPROPERTIES "
                           "('delta.deletedFileRetentionDuration' = 'interval 7 days');",
                    "note": "Skip this if the short retention is intended."})
    if "LIQUID_CLUSTERING_CANDIDATE" in codes:
        out.append({"sql": f"ALTER TABLE {quoted} CLUSTER BY (<columns>);",
                    "note": "Replace <columns> with columns your queries filter on. Check that "
                            "every client supports liquid clustering."})
    if "DELETION_VECTORS_OFF" in codes:
        out.append({"sql": f"ALTER TABLE {quoted} SET TBLPROPERTIES "
                           "('delta.enableDeletionVectors' = 'true');",
                    "note": "Upgrades the table protocol. Check that every client supports it."})
    return out


def _active_spark() -> Any:
    try:
        from pyspark.sql import SparkSession
    except ImportError:
        return None
    return SparkSession.getActiveSession()


def diagnose(name: str, spark: Any = None, ai: bool = False,
             endpoint: str = "", **options: Any) -> Diagnosis:
    """Diagnose catalog.schema.table, or every table in catalog.schema."""
    try:
        parse(name, 2)
        is_schema = True
    except ValueError:
        parse(name, 3)
        is_schema = False
    spark = spark or _active_spark()
    ai = ai or bool(endpoint)
    if ai and spark is None:
        raise ValueError("AI explanations need a Spark session")
    provider = AiProvider(spark, endpoint) if ai else None
    with HealthChecker(spark=spark, **options) as checker:
        if is_schema:
            result = checker.scan(name).to_dict()
            catalog, schema = parse(name, 2)
            for table in result["tables"]:
                short = table["full_name"][len(f"{catalog}.{schema}."):]
                table["suggested_sql"] = suggest_sql(table, qualified(catalog, schema, short))
                # In a schema scan, spend model calls only on tables that need a look.
                if provider and table["status"] in ("REVIEW", "NEEDS_ATTENTION"):
                    _add_advice(table, provider)
            return Diagnosis(result)
        result = checker.scan_table(name).to_dict()
        result["suggested_sql"] = suggest_sql(result, name)
        if provider:
            _add_advice(result, provider)
        return Diagnosis(result)
