"""Run the ML layer's CPU work (model load, encoding, rescoring) off the asyncio event loop.

Agent tools are coroutines awaited on the API's event loop; calling the encoder directly from one would stall
every other request and agent run for as long as the model works. ``run_ml`` hands the call to a small,
bounded thread pool (``ML_WORKERS`` threads, so a burst of reviews cannot take every CPU) and awaits it.

Work that touches the database opens its own session in the worker thread (``in_session``): a SQLAlchemy
session must not be shared between threads.
"""

from __future__ import annotations

import asyncio
import functools
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy.engine import Connection, Engine
from sqlmodel import Session

from app.ml.settings import get_ml_settings

_executor: ThreadPoolExecutor | None = None
_lock = threading.Lock()


def _pool() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        with _lock:
            if _executor is None:
                workers = max(1, int(get_ml_settings().workers))
                _executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="ml")
    return _executor


async def run_ml[T](fn: Callable[..., T], /, *args: Any, **kwargs: Any) -> T:
    """Run ``fn(*args, **kwargs)`` in the ML thread pool and await its result."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_pool(), functools.partial(fn, *args, **kwargs))


def in_session[T](bind: Engine | Connection, fn: Callable[..., T], /, *args: Any, **kwargs: Any) -> T:
    """Call ``fn(session, *args, **kwargs)`` with a fresh session of its own (for use inside ``run_ml``)."""
    with Session(bind, expire_on_commit=False) as session:
        return fn(session, *args, **kwargs)
