"""Origin lock, client IP and request id: the first thing every request passes through.

In production the API runs on a public Render URL (https://northstar-api.onrender.com). Anyone who finds
that URL could skip Cloudflare (its WAF, rate limiting and caching) and hit the API directly. So the
Cloudflare Worker adds a long random secret header, ``x-pp-edge-secret``, and this middleware refuses every
request without it with 403, before any route, database or model code runs. Only ``GET /api/health`` (exact
path; it touches nothing) is exempt, so Render's health check and the keep-warm cron still work.

The same header decides what we trust: the Worker also sends the visitor's IP (``x-pp-client-ip``, from
Cloudflare's ``cf-connecting-ip``) and a request id. A client could send those headers too, so they are read
only when the secret matched. With EDGE_SECRET unset (local development, tests) the gate is off.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import re
import time
import uuid
from contextvars import ContextVar
from typing import Any

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings

EDGE_HEADER = "x-pp-edge-secret"
CLIENT_IP_HEADER = "x-pp-client-ip"
REQUEST_ID_HEADER = "x-request-id"
EXEMPT_PATHS = frozenset({"/api/health"})
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9-]{16,64}$")

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
access_log = logging.getLogger("app.access")


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def secret_matches(given: str | None, expected: str) -> bool:
    """Constant-time compare of fixed-length digests: neither the content nor the length leaks through
    timing."""
    if not expected or given is None:
        return False
    return hmac.compare_digest(_digest(given), _digest(expected))


def client_ip_from_scope(scope: Scope) -> str:
    """The visitor's IP: the Worker's header when the request came through the edge, else the socket peer."""
    state: dict[str, Any] = scope.get("state") or {}
    if state.get("via_edge"):
        value = Headers(scope=scope).get(CLIENT_IP_HEADER, "").strip()
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            pass
    client = scope.get("client")
    return client[0] if client else "unknown"


class EdgeMiddleware:
    """Pure ASGI middleware, so it never buffers: agent runs stream Server-Sent Events through it."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        secret = get_settings().edge_secret
        via_edge = secret_matches(headers.get(EDGE_HEADER), secret)
        incoming_id = headers.get(REQUEST_ID_HEADER, "")
        request_id = incoming_id if via_edge and _REQUEST_ID_RE.match(incoming_id) else uuid.uuid4().hex
        state = scope.setdefault("state", {})
        state["via_edge"] = via_edge
        state["request_id"] = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 0

        async def send_with_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                message["headers"] = [
                    *[(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"],
                    (b"x-request-id", request_id.encode()),
                ]
            await send(message)

        try:
            if secret and not via_edge and scope["path"] not in EXEMPT_PATHS:
                refuse = JSONResponse(
                    {"detail": "Forbidden"}, status_code=403, headers={"cache-control": "no-store"}
                )
                await refuse(scope, receive, send_with_id)
            else:
                await self.app(scope, receive, send_with_id)
        finally:
            # Method, path (no query string: it can hold search terms), status and time. No IP, no user agent.
            access_log.info(
                "%s %s %s %.0fms",
                scope["method"],
                scope["path"],
                status_code,
                (time.perf_counter() - started) * 1000,
            )
            request_id_var.reset(token)
