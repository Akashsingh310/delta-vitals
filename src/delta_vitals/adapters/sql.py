"""SQL Warehouse adapter for use outside a workspace."""
import os
import re
from typing import Any, Dict

from ..errors import ConfigError, DeltaVitalsError, safe_message
from .base import Adapter


class SqlWarehouseAdapter(Adapter):
    mode = "sql"

    def __init__(self, connection: Any):
        self.connection = connection

    def _query(self, sql, params=None):
        with self.connection.cursor() as cursor:
            if params:
                cursor.execute(sql, params)
            else:
                cursor.execute(sql)
            columns = [c[0] for c in cursor.description]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def close(self):
        self.connection.close()


def clean_host(value: str) -> str:
    """Accept a hostname or an https:// workspace URL; the token is only sent to that host."""
    host = value.strip().removeprefix("https://").rstrip("/")
    if not re.fullmatch(r"[A-Za-z0-9.\-]+", host):
        raise ConfigError("DATABRICKS_SERVER_HOSTNAME must be a plain hostname, for example "
                          "adb-123.4.azuredatabricks.net")
    return host


def make_sql_adapter(timeout_seconds: int = 120) -> SqlWarehouseAdapter:
    env = os.environ
    host, path = env.get("DATABRICKS_SERVER_HOSTNAME"), env.get("DATABRICKS_HTTP_PATH")
    client_id, secret = env.get("DATABRICKS_CLIENT_ID"), env.get("DATABRICKS_CLIENT_SECRET")
    token = env.get("DATABRICKS_TOKEN")
    missing = [k for k, v in (("DATABRICKS_SERVER_HOSTNAME", host),
                              ("DATABRICKS_HTTP_PATH", path)) if not v]
    if not (token or (client_id and secret)):
        missing.append("DATABRICKS_CLIENT_ID + DATABRICKS_CLIENT_SECRET (or DATABRICKS_TOKEN)")
    if missing:
        raise ConfigError("Missing environment variables: " + ", ".join(missing))
    host = clean_host(host or "")
    try:
        from databricks import sql
    except ImportError as exc:
        raise ConfigError("External mode requires: pip install 'delta-vitals[sql]'") from exc

    options: Dict[str, Any] = {"server_hostname": host, "http_path": path,
               "session_configuration": {"STATEMENT_TIMEOUT": str(timeout_seconds)}}
    if client_id and secret:  # OAuth M2M, preferred over a token
        try:
            from databricks.sdk.core import Config, oauth_service_principal
        except ImportError as exc:
            raise ConfigError("OAuth requires: pip install 'delta-vitals[sql]'") from exc

        def provider():
            return oauth_service_principal(Config(
                host=f"https://{host}", client_id=client_id, client_secret=secret))

        options["credentials_provider"] = provider
    else:
        options["access_token"] = token
    try:
        return SqlWarehouseAdapter(sql.connect(**options))
    except Exception as exc:
        raise DeltaVitalsError(
            "Could not connect to the SQL Warehouse (check credentials, HTTP path and that the "
            f"warehouse is available): {safe_message(exc)}") from exc
