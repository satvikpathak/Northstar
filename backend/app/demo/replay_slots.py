"""Caps on replay streams open at once (recorded runs: no model call, but each holds a connection).

Counted in this process, per client IP and overall. A slot older than ``STALE_AFTER_S`` is dropped, so a
stream that never ran its cleanup cannot hold a slot for ever.
"""

from __future__ import annotations

import threading
import time
from collections.abc import AsyncIterator
from typing import Any

from app.config import get_settings

STALE_AFTER_S = 300  # longer than any paced replay

_lock = threading.Lock()
_slots: dict[str, list[float]] = {}


def _prune(now: float) -> None:
    for ip in list(_slots):
        _slots[ip] = [t for t in _slots[ip] if now - t < STALE_AFTER_S]
        if not _slots[ip]:
            del _slots[ip]


def in_use() -> int:
    with _lock:
        _prune(time.monotonic())
        return sum(len(v) for v in _slots.values())


def acquire(ip: str) -> bool:
    """Take a slot for ``ip``; False when its own or the overall cap is full."""
    s = get_settings()
    now = time.monotonic()
    with _lock:
        _prune(now)
        total = sum(len(v) for v in _slots.values())
        if total >= s.replay_streams_total or len(_slots.get(ip, [])) >= s.replay_streams_ip:
            return False
        _slots.setdefault(ip, []).append(now)
        return True


def release(ip: str) -> None:
    with _lock:
        held = _slots.get(ip)
        if held:
            held.pop(0)
            if not held:
                del _slots[ip]


def reset() -> None:
    with _lock:
        _slots.clear()


async def guarded(ip: str, events: AsyncIterator[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
    """Yield the replay's events and give the slot back however the stream ends."""
    try:
        async for event in events:
            yield event
    finally:
        release(ip)
