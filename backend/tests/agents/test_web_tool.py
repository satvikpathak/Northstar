import httpx
import pytest
import respx

from app.agents.tools import web
from app.agents.tools.registry import get_tool


async def call(name, args, ctx=None):
    return await get_tool(name).handler(ctx, args)


# ---------------------------------------------------------------- verify_url + SSRF guard


@respx.mock
async def test_verify_url_head_ok():
    respx.head("https://huggingface.co/datasets/stanfordnlp/imdb").respond(200)
    out = await call("verify_url", {"url": "https://huggingface.co/datasets/stanfordnlp/imdb"})
    assert out.output["ok"] is True and out.output["status"] == 200 and out.output["method"] == "HEAD"


@respx.mock
async def test_verify_url_falls_back_to_get_and_follows_redirects():
    respx.head("https://doi.org/10.1/x").respond(405)
    respx.get("https://doi.org/10.1/x").respond(302, headers={"Location": "https://publisher.example/a"})
    respx.get("https://publisher.example/a").respond(200)
    result = await web.verify_url("https://doi.org/10.1/x")
    assert result["ok"] is True
    assert result["method"] == "GET"
    assert result["final_url"] == "https://publisher.example/a"
    assert result["redirects"] == 1


@respx.mock
async def test_verify_url_reports_dead_links():
    respx.head("https://example.org/gone").respond(404)
    respx.get("https://example.org/gone").respond(404)
    result = await web.verify_url("https://example.org/gone")
    assert result["ok"] is False and result["status"] == 404


@respx.mock
async def test_verify_url_network_error_is_not_raised():
    respx.head("https://down.example/").mock(side_effect=httpx.ConnectError("refused"))
    respx.get("https://down.example/").mock(side_effect=httpx.ConnectError("refused"))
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
    respx.head("https://short.example/x").respond(301, headers={"Location": "http://127.0.0.1:6379/"})
    internal = respx.head("http://127.0.0.1:6379/").respond(200)
    result = await web.verify_url("https://short.example/x")
    assert result["ok"] is False and result["blocked"] is True
    assert "Redirect blocked" in result["error"]
    assert internal.call_count == 0


@respx.mock
async def test_too_many_redirects():
    for i in range(8):
        respx.head(f"https://loop.example/{i}").respond(
            302, headers={"Location": f"https://loop.example/{i + 1}"}
        )
        respx.get(f"https://loop.example/{i}").respond(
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
