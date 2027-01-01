"""Counts what one run uses: searches, AI answers and tokens. So the price of a prospect is a number, not a feeling."""
from contextvars import ContextVar

_now: ContextVar[dict | None] = ContextVar("used", default=None)


def begin(used: dict) -> None:
    _now.set(used)


def add(what: str, n: int = 1) -> None:
    used = _now.get()
    if used is not None:
        used[what] = used.get(what, 0) + n
