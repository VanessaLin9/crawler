"""Bounded retries for a callable that opens and reads an HTTP response."""

from __future__ import annotations

import errno
import random
import socket
import sys
import time
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from typing import TypeVar
from urllib.error import HTTPError, URLError

T = TypeVar("T")
_TRANSIENT_ERRNOS = {
    None,  # Some network libraries raise OSError without an errno.
    errno.EAGAIN,
    errno.EINTR,
    errno.EPIPE,
    errno.ECONNABORTED,
    errno.ECONNREFUSED,
    errno.ECONNRESET,
    errno.ENETDOWN,
    errno.ENETRESET,
    errno.ENETUNREACH,
    errno.EHOSTUNREACH,
    errno.ETIMEDOUT,
}


def _is_retryable(error: OSError) -> bool:
    if isinstance(error, HTTPError):
        return error.code == 429 or error.code >= 500
    return isinstance(
        error, (TimeoutError, URLError, ConnectionError, socket.gaierror, socket.herror)
    ) or error.errno in _TRANSIENT_ERRNOS


def _retry_after(error: OSError) -> float:
    if not isinstance(error, HTTPError) or error.headers is None:
        return 0.0
    value = error.headers.get("Retry-After")
    if not value:
        return 0.0
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            return 0.0


def request_with_retry(
    request: Callable[[], T],
    *,
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 8.0,
    sleep: Callable[[float], None] | None = None,
    jitter: Callable[[], float] | None = None,
) -> T:
    """Retry transient failures, then re-raise the final exception unchanged.

    The callable must include reading the body and closing the response. Delay
    is exponential plus up to 0.25s jitter; Retry-After is a minimum delay,
    subject to the same cap. Defaults resolve at call time for easy patching.
    """
    if max_attempts < 1 or base_delay < 0 or max_delay < 0:
        raise ValueError("attempts must be positive and delays non-negative")
    sleep = sleep if sleep is not None else time.sleep
    jitter = jitter if jitter is not None else lambda: random.uniform(0.0, 0.25)
    backoff = min(base_delay, max_delay)
    for attempt in range(1, max_attempts + 1):
        try:
            return request()
        except OSError as error:
            if attempt == max_attempts or not _is_retryable(error):
                raise
            delay = min(max_delay, max(backoff + jitter(), _retry_after(error)))
            # HTTPError owns a response body; release it before the next open.
            if isinstance(error, HTTPError):
                error.close()
            print(
                f"HTTP retry {attempt + 1}/{max_attempts} in {delay:.2f}s "
                f"({type(error).__name__})",
                file=sys.stderr,
            )
            sleep(delay)
            backoff = min(backoff * 2, max_delay)
