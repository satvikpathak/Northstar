import httpx
import pytest
import respx

from app.agents.tools import web
from app.agents.tools.registry import get_tool

from .conftest import pin


async def call(name, args, ctx=None):
    return await get_tool(name).handler(ctx, args)


# ---------------------------------------------------------------- verify_url + SSRF guard


@respx.mock
async def test_verify_url_head_ok():
    respx.head(pin("https://huggingface.co/datasets/stanfordnlp/imdb")).respond(200)
    out = await call("verify_url", {"url": "https://huggingface.co/datasets/stanfordnlp/imdb"})
    assert out.output["ok"] is True and out.output["status"] == 200 and out.output["method"] == "HEAD"


@respx.mock
async def test_verify_url_falls_back_to_get_and_follows_redirects():
    respx.head(pin("https://doi.org/10.1/x")).respond(405)
    respx.get(pin("https://doi.org/10.1/x")).respond(302, headers={"Location": "https://publisher.example/a"})
    respx.get(pin("https://publisher.example/a")).respond(200)
    result = await web.verify_url("https://doi.org/10.1/x")
    assert result["ok"] is True
    assert result["method"] == "GET"
    assert result["final_url"] == "https://publisher.example/a"
    assert result["redirects"] == 1


@respx.mock
async def test_verify_url_reports_dead_links():
    respx.head(pin("https://example.org/gone")).respond(404)
    respx.get(pin("https://example.org/gone")).respond(404)
    result = await web.verify_url("https://example.org/gone")
    assert result["ok"] is False and result["status"] == 404


@respx.mock
async def test_verify_url_network_error_is_not_raised():
    respx.head(pin("https://down.example/")).mock(side_effect=httpx.ConnectError("refused"))
    respx.get(pin("https://down.example/")).mock(side_effect=httpx.ConnectError("refused"))
    result = await web.verify_url("https://down.example/")
    assert result["ok"] is False and "ConnectError" in result["error"]


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/admin",
        "http://localhost:8000/api/health",
        "http://10.0.0.5/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://192.168.1.1/",
        "http://100.64.0.1/",
        "http://intranet.corp.test/wiki",
        "http://rebind.test/",
        "file:///etc/passwd",
        "ftp://example.org/file",
        "https:///nohost",
    ],
)
@respx.mock(assert_all_mocked=True)
async def test_ssrf_guard_blocks_internal_targets_without_any_request(url):
    result = await web.verify_url(url)
    assert result["ok"] is False
    assert result.get("blocked") is True
    assert respx.calls.call_count == 0


@respx.mock
async def test_ssrf_guard_checks_every_redirect_hop():
    respx.head(pin("https://short.example/x")).respond(301, headers={"Location": "http://127.0.0.1:6379/"})
    internal = respx.head("http://127.0.0.1:6379/").respond(200)
    result = await web.verify_url("https://short.example/x")
    assert result["ok"] is False and result["blocked"] is True
    assert "Redirect blocked" in result["error"]
    assert internal.call_count == 0


@respx.mock
async def test_too_many_redirects():
    for i in range(8):
        respx.head(pin(f"https://loop.example/{i}")).respond(
            302, headers={"Location": f"https://loop.example/{i + 1}"}
        )
        respx.get(pin(f"https://loop.example/{i}")).respond(
            302, headers={"Location": f"https://loop.example/{i + 1}"}
        )
    result = await web.verify_url("https://loop.example/0")
    assert result["ok"] is False and "TooManyRedirects" in result["error"]


def test_is_public_ip():
    assert web.is_public_ip("93.184.216.34")
    assert web.is_public_ip("2606:4700:4700::1111")
    for ip in (
        "127.0.0.1",
        "10.0.0.1",
        "172.16.0.1",
        "169.254.1.1",
        "0.0.0.0",
        "::1",
        "fe80::1",
        "224.0.0.1",
    ):
        assert not web.is_public_ip(ip), ip


@respx.mock
async def test_connection_is_pinned_to_the_checked_address():
    route = respx.head(pin("https://huggingface.co/datasets/x")).respond(200)
    result = await web.verify_url("https://huggingface.co/datasets/x")
    assert result["ok"] is True and result["final_url"] == "https://huggingface.co/datasets/x"
    request = route.calls.last.request
    assert request.headers["host"] == "huggingface.co"
    assert request.extensions["sni_hostname"] == "huggingface.co"


@respx.mock
async def test_dns_is_resolved_once_per_hop_so_rebinding_cannot_swap_the_target():
    answers = iter([["93.184.216.99"], ["127.0.0.1"]])
    lookups = []

    async def rebinding(host):
        lookups.append(host)
        return next(answers)

    web.set_resolver(rebinding)
    route = respx.head("https://93.184.216.99/x").respond(200)
    result = await web.verify_url("https://evil-rebind.example/x")
    # one lookup for the up-front check, one for the hop; the request goes to the address the hop checked
    assert result["ok"] is False and result.get("blocked") is True
    assert route.call_count == 0 and len(lookups) == 2


@pytest.mark.parametrize("ip", ["2002:7f00:1::", "64:ff9b::7f00:1", "64:ff9b::a00:1", "::ffff:10.0.0.1"])
def test_ipv6_wrappers_of_private_ipv4_are_not_public(ip):
    assert not web.is_public_ip(ip)


@respx.mock
async def test_falls_back_to_the_next_checked_address_and_prefers_ipv4():
    async def dual_stack(host):
        return ["2600:9000::1", "3.1.2.3", "3.1.2.4"]

    web.set_resolver(dual_stack)
    first = respx.head("https://3.1.2.3/x").mock(side_effect=httpx.ConnectError("unreachable"))
    second = respx.head("https://3.1.2.4/x").respond(200)
    v6 = respx.head("https://[2600:9000::1]/x").respond(200)
    result = await web.verify_url("https://cdn.example/x")
    assert result["ok"] is True
    assert (first.call_count, second.call_count, v6.call_count) == (1, 1, 0)
