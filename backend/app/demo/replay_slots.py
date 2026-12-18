"""Caps on replay streams open at once (recorded runs: no model call, but each holds a connection).

Counted in this process, per client IP and overall. A slot older than ``STALE_AFTER_S`` is dropped, so a
stream that never ran its cleanup cannot hold a slot for ever.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections.abc import AsyncIterator
from typing import Any

from app.config import get_settings

STALE_AFTER_S = 300  # longer than any paced replay

_lock = threading.Lock()
_slots: dict[str, list[tuple[int, float]]] = {}  # ip -> (slot id, taken at)
_ids = itertools.count(1)


def _prune(now: float) -> None:
    for ip in list(_slots):
        _slots[ip] = [(sid, t) for sid, t in _slots[ip] if now - t < STALE_AFTER_S]
        if not _slots[ip]:
            del _slots[ip]


def in_use() -> int:
    with _lock:
        _prune(time.monotonic())
        return sum(len(v) for v in _slots.values())


def has_room(ip: str) -> bool:
    """Whether ``ip`` could take a slot now (the 429 check before a stream opens; takes nothing)."""
    s = get_settings()
    with _lock:
        _prune(time.monotonic())
        total = sum(len(v) for v in _slots.values())
        return total < s.replay_streams_total and len(_slots.get(ip, [])) < s.replay_streams_ip


def acquire(ip: str) -> int | None:
    """Take a slot for ``ip`` and return its id; None when its own or the overall cap is full."""
    s = get_settings()
    now = time.monotonic()
    with _lock:
        _prune(now)
        total = sum(len(v) for v in _slots.values())
        if total >= s.replay_streams_total or len(_slots.get(ip, [])) >= s.replay_streams_ip:
            return None
        slot = next(_ids)
        _slots.setdefault(ip, []).append((slot, now))
        return slot


def release(ip: str, slot: int) -> None:
    """Give back this slot (and only this one: an expired slot is already gone)."""
    with _lock:
        held = [s for s in _slots.get(ip, []) if s[0] != slot]
        if held:
            _slots[ip] = held
        else:
            _slots.pop(ip, None)


def reset() -> None:
    with _lock:
        _slots.clear()


BUSY_MESSAGE = "The demo is busy right now. Please try again in a minute."


async def guarded(ip: str, events: AsyncIterator[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
    """Yield the replay's events while holding a slot.

    The slot is taken on the first step, not when the response is built: a stream the client drops before
    it starts never takes one, and once taken the ``finally`` gives it back however the stream ends."""
    slot = acquire(ip)
    if slot is None:  # filled up between the check and the first byte
        yield {"type": "error", "data": {"message": BUSY_MESSAGE}}
        return
    try:
        async for event in events:
            yield event
    finally:
        release(ip, slot)
