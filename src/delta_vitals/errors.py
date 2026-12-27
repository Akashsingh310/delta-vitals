"""Error types, classification and secret redaction."""
import re

_SECRET_PATTERNS = [
    re.compile(r"dapi[a-zA-Z0-9\-]{16,}"),
    re.compile(r"dose[a-f0-9]{28,}"),  # Databricks OAuth secret
    re.compile(r"(?i)(authorization['\"]?\s*[=:]\s*['\"]?basic\s+)[^\s'\"]+"),
    re.compile(r"(?i)bearer\s+[a-z0-9._~+/=\-]+"),
    re.compile(r"(://[^/\s:@]+:)[^/\s@]+(?=@)"),  # user:password in a URL
    re.compile(r"(?i)((?:access_token|token|password|pwd|client_secret|secret|sig)['\"]?"
               r"\s*[=:]\s*['\"]?)[^\s;&,'\"]+"),
    re.compile(r"eyJ[\w\-]+\.[\w\-]+\.[\w\-]+"),
]


class DeltaVitalsError(Exception):
    """Base error with a message that is safe to show."""


class SchemaError(DeltaVitalsError):
    pass


class ConfigError(DeltaVitalsError):
    pass


def redact(text: str) -> str:
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(lambda m: (m.group(1) if m.groups() else "") + "[REDACTED]", text)
    return text


def safe_message(exc: BaseException, limit: int = 400) -> str:
    """First line(s) of an error without JVM stack traces or secrets."""
    text = str(exc).split("JVM stacktrace:")[0].strip()
    return redact(f"{type(exc).__name__}: {text}")[:limit]


def _has_status(text: str, *codes: str) -> bool:
    """Match whole numbers only, so an id such as 14031 is not read as HTTP 403."""
    return re.search(rf"\b(?:{'|'.join(codes)})\b", text) is not None


def classify(exc: BaseException) -> str:
    text = str(exc).upper()
    if any(k in text for k in ("PERMISSION_DENIED", "INSUFFICIENT_PERMISSIONS",
                               "INSUFFICIENT_PRIVILEGES", "DOES NOT HAVE")
           ) or _has_status(text, "403"):
        return "permission_denied"
    if any(k in text for k in ("INVALID ACCESS TOKEN", "TOKEN EXPIRED", "UNAUTHENTICATED")
           ) or _has_status(text, "401"):
        return "authentication"
    if any(k in text for k in ("TABLE_OR_VIEW_NOT_FOUND", "SCHEMA_NOT_FOUND", "NOT FOUND")):
        return "not_found"
    if any(k in text for k in ("UNSUPPORTED", "PARSE_SYNTAX_ERROR", "NOT SUPPORTED")):
        return "unsupported"
    if is_transient(exc):
        return "transient"
    return "unknown"


def is_transient(exc: BaseException) -> bool:
    text = f"{type(exc).__name__} {exc}".upper()
    return any(k in text for k in ("TIMEOUT", "TIMED OUT", "TEMPORARILY_UNAVAILABLE",
                                   "CONNECTION RESET", "CONNECTIONERROR")
               ) or _has_status(text, "429", "503")
