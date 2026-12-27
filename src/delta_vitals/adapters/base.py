"""Shared read-only query logic. Subclasses only implement `_query`."""
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from ..errors import SchemaError, classify, safe_message
from ..identifiers import qualified

_READ_PREFIXES = ("SELECT ", "SHOW ", "DESCRIBE ")
_QUOTED_IDENTIFIER = re.compile(r"`(?:``|[^`])*`")
_UNSAFE = re.compile(r"[;'\"`]|--|/\*")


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
        self._check(sql)
        return self._query(sql, params)

    @staticmethod
    def _check(sql: str) -> None:
        """Defence in depth: every statement leaving this library must be a single read.

        Values are bound as parameters, so string literals and comments are never needed. Blocking
        them means a quote cannot hide a second statement from this check.
        """
        rest = _QUOTED_IDENTIFIER.sub("", sql)
        if not sql.lstrip().upper().startswith(_READ_PREFIXES) or _UNSAFE.search(rest):
            raise RuntimeError("Blocked a non read-only statement")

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

    def object_type(self, catalog: str, schema: str, name: str) -> str:
        """Type from information_schema such as VIEW, or UNKNOWN."""
        rows = self.query(
            f"SELECT table_type FROM {qualified(catalog, 'information_schema')}.tables "
            "WHERE lower(table_schema) = lower(:schema) AND lower(table_name) = lower(:name)",
            {"schema": schema, "name": name})
        return str(rows[0].get("table_type") or "UNKNOWN") if rows else "UNKNOWN"

    def describe_detail(self, full_name: str) -> Dict[str, Any]:
        rows = self.query(f"DESCRIBE DETAIL {full_name}")
        if not rows:
            raise RuntimeError("DESCRIBE DETAIL returned no row")
        return rows[0]

    def describe_history(self, full_name: str, limit: int) -> List[Dict[str, Any]]:
        return self.query(f"DESCRIBE HISTORY {full_name} LIMIT {int(limit)}")

    def close(self) -> None:
        pass
