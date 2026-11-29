import dataclasses

import httpx
import pytest

from runoob_mcp import fetcher
from runoob_mcp.errors import Blocked, InvalidInput, NotFound, UpstreamUnavailable


@pytest.mark.parametrize(
    "url",
    [
        "http://www.runoob.com/",
        "https://www.runoob.com.attacker.test/",
        "https://evil.test/",
        "https://runoob.com.evil/",
        "https://www.runoob.com:8443/",
    ],
)
def test_check_url_rejects(url):
    with pytest.raises(InvalidInput):
        fetcher.check_url(url)


def test_check_url_accepts():
    assert fetcher.check_url("https://www.runoob.com/python3/x.html#a") == "https://www.runoob.com/python3/x.html"


def _client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.anyio
async def test_fetch_ok():
    def h(req):
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text="<html>ok</html>")

    async with _client(h) as c:
        url, text = await fetcher.fetch_html(c, "https://www.runoob.com/")
    assert "ok" in text and url == "https://www.runoob.com/"


@pytest.mark.anyio
async def test_redirect_to_foreign_host_rejected():
    def h(req):
        return httpx.Response(302, headers={"location": "https://evil.test/x"})

    async with _client(h) as c:
        with pytest.raises(InvalidInput):
            await fetcher.fetch_html(c, "https://www.runoob.com/")


@pytest.mark.anyio
async def test_redirect_loop_limited():
    def h(req):
        return httpx.Response(301, headers={"location": "/loop"})

    async with _client(h) as c:
        with pytest.raises(UpstreamUnavailable):
            await fetcher.fetch_html(c, "https://www.runoob.com/")


@pytest.mark.anyio
@pytest.mark.parametrize(
    "status,exc,message",
    [
        (404, NotFound, "页面不存在"),
        (403, Blocked, "上游拒绝访问"),
        (429, Blocked, "上游拒绝访问"),
        (500, UpstreamUnavailable, "上游暂时错误"),
        (502, UpstreamUnavailable, "上游暂时错误"),
        (503, UpstreamUnavailable, "上游暂时错误"),
    ],
)
async def test_status_mapping(status, exc, message):
    def h(req):
        return httpx.Response(status, headers={"content-type": "text/html"}, text="x")

    async with _client(h) as c:
        with pytest.raises(exc, match=message):
            await fetcher.fetch_html(c, "https://www.runoob.com/")


@pytest.mark.anyio
async def test_non_html_rejected():
    def h(req):
        return httpx.Response(200, headers={"content-type": "application/json"}, text="{}")

    async with _client(h) as c:
        with pytest.raises(UpstreamUnavailable):
            await fetcher.fetch_html(c, "https://www.runoob.com/")


@pytest.mark.anyio
async def test_oversize_rejected(monkeypatch):
    monkeypatch.setattr(
        fetcher, "SETTINGS", dataclasses.replace(fetcher.SETTINGS, max_html_bytes=100)
    )

    def h(req):
        return httpx.Response(200, headers={"content-type": "text/html"}, text="x" * 1000)

    async with _client(h) as c:
        with pytest.raises(UpstreamUnavailable):
            await fetcher.fetch_html(c, "https://www.runoob.com/")


@pytest.mark.anyio
async def test_timeout_mapped():
    def h(req):
        raise httpx.ReadTimeout("slow", request=req)

    async with _client(h) as c:
        with pytest.raises(UpstreamUnavailable, match="请求超时"):
            await fetcher.fetch_html(c, "https://www.runoob.com/")
