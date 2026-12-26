"""Shared read-only query logic. Subclasses only implement `_query`."""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from ..errors import SchemaError, classify, safe_message
from ..identifiers import qualified

_READ_PREFIXES = ("SELECT ", "SHOW ", "DESCRIBE ")


@dataclass
class TableRef:
    name: str
    table_type: str = "UNKNOWN"
    data_source_format: Optional[str] = None


class Adapter:
    mode = "base"

    def _query(self, sql: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def query(self, sql: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        # Defence in depth: every statement leaving this library must be a read.
        if not sql.lstrip().upper().startswith(_READ_PREFIXES) or ";" in _outside_quotes(sql):
            raise RuntimeError("Blocked a non read-only statement")
        return self._query(sql, params)

    def list_tables(self, catalog: str, schema: str) -> List[TableRef]:
        # information_schema gives types up front, so views are skipped without DESCRIBE.
        try:
            rows = self.query(
                f"SELECT table_name, table_type, data_source_format "
                f"FROM {qualified(catalog, 'information_schema')}.tables "
                f"WHERE lower(table_schema) = lower(:schema) ORDER BY table_name",
                {"schema": schema},
            )
            if rows:
                return [TableRef(r["table_name"], str(r.get("table_type") or "UNKNOWN"),
                                 r.get("data_source_format")) for r in rows]
        except Exception as exc:
            if classify(exc) in ("authentication", "transient"):
                raise
        # Fallback: hive_metastore, or an empty result that may mean "no such schema".
        try:
            rows = self.query(f"SHOW TABLES IN {qualified(catalog, schema)}")
        except Exception as exc:
            raise SchemaError(f"Cannot list {catalog}.{schema}: {safe_message(exc)}") from exc
        try:
            views = {r.get("viewName") for r in
                     self.query(f"SHOW VIEWS IN {qualified(catalog, schema)}")}
        except Exception:
            views = set()
        refs = {}
        for row in rows:
            name = row.get("tableName") or row.get("tablename")
            if name and not row.get("isTemporary", False):
                refs[name] = TableRef(name, "VIEW" if name in views else "UNKNOWN")
        return [refs[n] for n in sorted(refs)]

    def describe_detail(self, full_name: str) -> Dict[str, Any]:
        rows = self.query(f"DESCRIBE DETAIL {full_name}")
        if not rows:
            raise RuntimeError("DESCRIBE DETAIL returned no row")
        return rows[0]

    def describe_history(self, full_name: str, limit: int) -> List[Dict[str, Any]]:
        return self.query(f"DESCRIBE HISTORY {full_name} LIMIT {int(limit)}")

    def close(self) -> None:
        pass


def _outside_quotes(sql: str) -> str:
    """Return SQL with backtick-quoted identifiers removed."""
    return "".join(sql.split("`")[::2])
