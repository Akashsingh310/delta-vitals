import time
from typing import Callable, TypeVar

from .errors import is_transient

T = TypeVar("T")


def with_retry(call: Callable[[], T], retries: int, backoff: float,
               sleep: Callable[[float], None] = time.sleep) -> T:
    """Retry transient failures of read operations with exponential backoff."""
    for attempt in range(retries + 1):
        try:
            return call()
        except Exception as exc:
            if attempt == retries or not is_transient(exc):
                raise
            sleep(min(backoff * 2 ** attempt, 30))
    raise AssertionError("unreachable")
