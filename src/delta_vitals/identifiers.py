"""Parsing and quoting of Unity Catalog identifiers."""
from typing import List


def quote(value: str) -> str:
    if not value or "\x00" in value:
        raise ValueError("Identifier must be a non-empty string without NUL characters.")
    return "`" + value.replace("`", "``") + "`"


def qualified(*parts: str) -> str:
    return ".".join(quote(p) for p in parts)


def parse(name: str, expected: int) -> List[str]:
    """Split a dotted name, honouring backtick-quoted parts such as main.`a.b`.t."""
    parts: List[str] = []
    buf, i, quoted = "", 0, False
    while i < len(name):
        ch = name[i]
        if quoted:
            if ch == "`" and name[i + 1:i + 2] == "`":
                buf, i = buf + "`", i + 1
            elif ch == "`":
                quoted = False
                if name[i + 1:i + 2] not in ("", "."):
                    raise ValueError(f"Invalid identifier: {name!r}")
            else:
                buf += ch
        elif ch == "`":
            if buf:
                raise ValueError(f"Invalid identifier: {name!r}")
            quoted = True
        elif ch == ".":
            parts.append(buf)
            buf = ""
        else:
            buf += ch
        i += 1
    parts.append(buf)
    if quoted or len(parts) != expected or not all(parts) or any("\x00" in p for p in parts):
        shape = "catalog.schema" if expected == 2 else "catalog.schema.table"
        raise ValueError(f"Name must be in {shape} format, got {name!r}")
    return parts
