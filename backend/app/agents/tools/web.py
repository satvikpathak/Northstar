"""Outbound HTTP helpers and the verify_url tool (with an SSRF guard).

Every URL the agents check comes from model output or third-party APIs, so before each request (and each
redirect hop) the host is resolved and refused unless every address is public. Requests never follow
redirects automatically; hops are followed manually so each one is checked.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from app.agents.tools.registry import ToolContext, ToolOutput, obj, string, tool

USER_AGENT = "ProjectPilot/0.1 (academic project mentor; +https://github.com/)"
VERIFY_TIMEOUT = 8.0
MAX_REDIRECTS = 5


def http_client(
    timeout: float = 15.0, headers: dict[str, str] | None = None, **kwargs: Any
) -> httpx.AsyncClient:
    """The shared outbound client configuration (tests intercept it with respx)."""
    merged = {"User-Agent": USER_AGENT, **(headers or {})}
    return httpx.AsyncClient(timeout=timeout, headers=merged, **kwargs)


class UnsafeURLError(ValueError):
    """The URL is not http(s) or points at a private, loopback, link-local or otherwise internal address."""


Resolver = Callable[[str], Awaitable[list[str]]]


async def _system_resolver(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(info[4][0] for info in infos))  # keep the resolver's order, drop repeats


_resolver: Resolver = _system_resolver


def set_resolver(resolver: Resolver | None) -> None:
    """Swap the DNS resolver (tests use a static map so they never touch the network)."""
    global _resolver
    _resolver = resolver or _system_resolver


NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")


def is_public_ip(value: str) -> bool:
    addr = ipaddress.ip_address(value.split("%", 1)[0])
    if isinstance(addr, ipaddress.IPv6Address):
        # unwrap IPv6 forms that embed an IPv4 address (mapped, 6to4, NAT64) and check the inner address
        if addr.ipv4_mapped is not None:
            addr = addr.ipv4_mapped
        elif addr.sixtofour is not None:
            addr = addr.sixtofour
        elif addr in NAT64_PREFIX:
            addr = ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
    return addr.is_global and not addr.is_multicast


async def ensure_public_url(url: str) -> list[str]:
    """Check that ``url`` is http(s) and its host resolves only to public addresses.

    Returns the checked addresses to try, IPv4 first (many containers have no IPv6 route).
    Raises UnsafeURLError otherwise.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UnsafeURLError(f"Only http and https URLs can be checked (got {parts.scheme or 'none'}).")
    host = parts.hostname
    if not host:
        raise UnsafeURLError("The URL has no host.")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        addresses = [str(literal)]
    else:
        if host.lower() == "localhost" or host.lower().endswith((".localhost", ".local", ".internal")):
            raise UnsafeURLError(f"Refusing to fetch internal host {host}.")
        try:
            addresses = await _resolver(host)
        except (OSError, UnicodeError) as exc:
            raise UnsafeURLError(f"Could not resolve {host}.") from exc
    if not addresses:
        raise UnsafeURLError(f"Could not resolve {host}.")
    for address in addresses:
        if not is_public_ip(address):
            raise UnsafeURLError(f"Refusing to fetch {host}: it resolves to a non-public address.")
    return sorted(addresses, key=lambda a: ":" in a)  # stable: IPv4 before IPv6


def pinned_request(client: httpx.AsyncClient, method: str, url: str, address: str) -> httpx.Request:
    """Build a request that connects to the already-checked ``address`` (no second DNS lookup, so a
    rebinding DNS answer cannot redirect the connection), keeping the Host header and TLS SNI of ``url``."""
    original = httpx.URL(url)
    target = original.copy_with(host=address)
    host_header = original.host if original.port is None else f"{original.host}:{original.port}"
    extensions = {"sni_hostname": original.host} if original.scheme == "https" else {}
    return client.build_request(method, target, headers={"Host": host_header}, extensions=extensions)


async def _send_pinned(method: str, url: str, addresses: list[str]) -> httpx.Response:
    """Try each checked address in turn. A fresh client per attempt, so no pooled connection opened for
    another host name (SNI) is reused."""
    last_error: httpx.TransportError | None = None
    for address in addresses:
        async with http_client(timeout=VERIFY_TIMEOUT) as client:
            try:
                response = await client.send(pinned_request(client, method, url, address), stream=True)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                last_error = exc
                continue
            await response.aclose()  # never download bodies
            return response
    assert last_error is not None
    raise last_error


async def _request_following_redirects(method: str, url: str) -> tuple[int, str, int]:
    """Send ``method``, following up to MAX_REDIRECTS hops and checking each. Returns (status, url, hops)."""
    current = url
    for hops in range(MAX_REDIRECTS + 1):
        addresses = await ensure_public_url(current)
        response = await _send_pinned(method, current, addresses)
        location = response.headers.get("location")
        if response.is_redirect and location:
            current = urljoin(current, location)
            continue
        return response.status_code, current, hops
    raise httpx.TooManyRedirects(f"More than {MAX_REDIRECTS} redirects")


async def verify_url(url: str) -> dict[str, Any]:
    """HEAD the URL (GET fallback when HEAD fails or is refused). Never raises for network problems."""
    result: dict[str, Any] = {"url": url, "ok": False, "status": None, "final_url": None, "error": None}
    try:
        await ensure_public_url(url)
    except UnsafeURLError as exc:
        result["error"] = str(exc)
        result["blocked"] = True
        return result
    for method in ("HEAD", "GET"):
        try:
            status, final_url, hops = await _request_following_redirects(method, url)
        except UnsafeURLError as exc:
            result.update(error=f"Redirect blocked: {exc}", blocked=True, ok=False)
            return result
        except httpx.HTTPError as exc:
            result["error"] = f"{type(exc).__name__}: {exc}"[:200]
            continue
        result.update(status=status, final_url=final_url, redirects=hops, method=method, error=None)
        result["ok"] = 200 <= status < 400
        if result["ok"]:
            break
    return result


@tool(
    "verify_url",
    "Check that a link really resolves: sends HEAD (falling back to GET), follows redirects and returns the "
    "HTTP status, ok flag and final URL. Use it on every dataset or resource link before you recommend or "
    "save it. Internal and private addresses are refused.",
    obj({"url": string("Absolute http(s) URL to check.")}),
)
async def verify_url_tool(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    result = await verify_url(args["url"].strip())
    if result["ok"]:
        summary = f"{result['status']} OK -> {result['final_url']}"
    else:
        summary = f"not reachable ({result['status'] or result['error']})"
    return ToolOutput(result, summary)
