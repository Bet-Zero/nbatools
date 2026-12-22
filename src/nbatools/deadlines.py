"""Request deadlines shared across I/O and transport."""

import time
from contextvars import ContextVar

_QUERY_WORK_DEADLINE: ContextVar[float | None] = ContextVar("query_work_deadline", default=None)


class QueryWorkExpired(TimeoutError):
    """A worker ran out of its own request budget."""


class QueryReadTimeout(Exception):
    """A required remote read timed out before the overall query deadline.

    Keep this separate from OSError (including TimeoutError). Missing local files
    can establish coverage gaps, but a transport timeout cannot.
    """


def remaining_query_work() -> float | None:
    """Seconds left for the admitted worker, or None outside a public query."""
    deadline = _QUERY_WORK_DEADLINE.get()
    if deadline is None:
        return None
    return _time_until(deadline)


def _time_until(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise QueryWorkExpired("Query work deadline expired")
    return remaining
