"""Slows down password guessing.

Failures are counted in memory per client address and account, so the count is
lost on restart and is not shared between several server processes.
"""
from __future__ import annotations

import threading
import time

MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60

_failures: dict[tuple[str, str], list[float]] = {}
_lock = threading.Lock()


def _recent(key: tuple[str, str], now: float) -> list[float]:
    return [t for t in _failures.get(key, []) if now - t < WINDOW_SECONDS]


def seconds_until_allowed(key: tuple[str, str]) -> int:
    """0 when another attempt is allowed, otherwise how long to wait."""
    now = time.monotonic()
    with _lock:
        recent = _recent(key, now)
        if len(recent) < MAX_FAILURES:
            return 0
        return max(1, int(recent[0] + WINDOW_SECONDS - now) + 1)


def record_failure(key: tuple[str, str]) -> None:
    now = time.monotonic()
    with _lock:
        for other in list(_failures):
            if not _recent(other, now):
                del _failures[other]
        _failures[key] = _recent(key, now) + [now]


def clear(key: tuple[str, str]) -> None:
    with _lock:
        _failures.pop(key, None)
