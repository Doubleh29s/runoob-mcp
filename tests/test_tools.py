"""工具层测试：拦截网络，只验证参数校验、分页、截断与错误映射。"""

import pytest

from runoob_mcp import parser, server
from runoob_mcp.config import BASE_URL
from runoob_mcp.errors import InvalidInput, StructureChanged

HOME_HTML = (
    '<html><body><div class="codelist"><h2>Python</h2>'
    '<a class="item-top" href="/python3/python3-tutorial.html"><h4>【Python3】</h4>Python3 教程</a>'
    '<a class="item-top" href="/python3/python3-intro.html"><h4>【简介】</h4>简介</a>'
    '<a class="item-top" href="/python3/python3-tutorial.html"><h4>【重复】</h4>重复</a>'
    '</div><div class="codelist"><h2>HTML</h2>'
    '<a class="item-top" href="/html/html-tutorial.html"><h4>【HTML】</h4>HTML 教程</a>'
    "</div></body></html>"
)

TOC_HTML = (
    '<html><body><div id="leftcolumn">'
    '<a data-p="par" href="/python3/a.html">A</a>'
    '<a data-p="par" href="/python3/b.html">B</a>'
    "</div></body></html>"
)

CONTENT_HTML = (
    '<html><head><title>章节 | 菜鸟教程</title></head><body>'
    '<div id="content"><h1>第 1 章</h1><p>' + "长文本" * 200 + "</p></div></body></html>"
)


@pytest.fixture(autouse=True)
def _no_cache():
    server._cache._data.clear()
    yield
    server._cache._data.clear()


@pytest.fixture
def fake_fetch(monkeypatch):
    pages = {}

    async def _fetch(client, url):
        if url not in pages:
            raise AssertionError(f"unexpected fetch: {url}")
        return url, pages[url]

    monkeypatch.setattr(server, "fetch_html", _fetch)
    return pages


@pytest.fixture
def counted_fetch(monkeypatch):
    pages = {}
    calls = []

    async def _fetch(client, url):
        calls.append(url)
        if url not in pages:
            raise AssertionError(f"unexpected fetch: {url}")
        return url, pages[url]

    monkeypatch.setattr(server, "fetch_html", _fetch)
    return pages, calls


@pytest.mark.anyio
async def test_list_tutorials_pagination(fake_fetch):
    fake_fetch[BASE_URL] = HOME_HTML
    first = await server.list_tutorials(limit=2)
    assert first["total"] == 3  # 去重后 3 条
    assert first["has_more"] is True
    second = await server.list_tutorials(limit=2, offset=2)
    assert len(second["items"]) == 1
    assert second["has_more"] is False
    urls = [i["url"] for i in first["items"] + second["items"]]
    assert len(urls) == len(set(urls))
    assert first["category"] is None
    assert all(i["category"] for i in first["items"])


@pytest.mark.anyio
async def test_list_tutorials_category(fake_fetch):
    fake_fetch[BASE_URL] = HOME_HTML
    res = await server.list_tutorials(category=" HTML ")
    assert res["category"] == "HTML"
    assert res["total"] == 1
    with pytest.raises(InvalidInput) as err:
        await server.list_tutorials(category="Rust")
    assert "Python" in str(err.value)


@pytest.mark.anyio
async def test_toc_tool(fake_fetch):
    url = "https://www.runoob.com/python3/python3-tutorial.html"
    fake_fetch[url] = TOC_HTML
    res = await server.get_tutorial_toc(tutorial_url=url)
    assert res["total"] == 2
    assert res["items"][0]["order"] == 1
    assert res["source_url"] == url


@pytest.mark.anyio
async def test_toc_structure_error_propagates(fake_fetch):
    url = "https://www.runoob.com/python3/python3-tutorial.html"
    fake_fetch[url] = "<html><body>目录结构已变化</body></html>"
    with pytest.raises(StructureChanged, match="未找到教程目录"):
        await server.get_tutorial_toc(tutorial_url=url)


@pytest.mark.anyio
async def test_content_truncation(fake_fetch):
    url = "https://www.runoob.com/python3/python3-intro.html"
    fake_fetch[url] = CONTENT_HTML
    res = await server.get_tutorial_content(url=url, max_chars=50)
    assert res["truncated"] is True
    assert "内容已截断" in res["content_markdown"]
    assert res["title"] == "第 1 章"
    assert res["source_url"] == url

    full = await server.get_tutorial_content(url=url, max_chars=30000)
    assert full["truncated"] is False


@pytest.mark.anyio
async def test_content_rejects_foreign_url():
    with pytest.raises(InvalidInput):
        await server.get_tutorial_content(url="https://evil.test/x")
    with pytest.raises(InvalidInput):
        await server.get_tutorial_content(url="http://www.runoob.com/python3/python3-intro.html")


@pytest.mark.anyio
async def test_structure_error_propagates(fake_fetch):
    url = "https://www.runoob.com/python3/python3-intro.html"
    fake_fetch[url] = "<html><body>no content</body></html>"
    with pytest.raises(StructureChanged):
        await server.get_tutorial_content(url=url)


def test_parser_module_not_networked():
    assert parser.parse_homepage  # 纯函数，无 httpx 依赖


@pytest.mark.anyio
async def test_list_tutorials_cache_and_refresh(counted_fetch):
    pages, calls = counted_fetch
    pages[BASE_URL] = HOME_HTML
    cached = await server.list_tutorials()
    await server.list_tutorials()
    assert cached["total"] == 3
    assert calls == [BASE_URL]

    pages[BASE_URL] = HOME_HTML + (
        '<div class="codelist"><h2>Go</h2>'
        '<a class="item-top" href="/go/go-tutorial.html"><h4>【Go】</h4>Go 教程</a>'
        "</div>"
    )
    refreshed = await server.list_tutorials(refresh=True)
    assert refreshed["total"] == 4
    assert calls == [BASE_URL, BASE_URL]

    await server.list_tutorials()
    assert calls == [BASE_URL, BASE_URL]  # refresh 的结果也写回缓存


@pytest.mark.anyio
async def test_toc_cache_and_refresh(counted_fetch):
    pages, calls = counted_fetch
    url = "https://www.runoob.com/python3/python3-tutorial.html"
    pages[url] = TOC_HTML
    cached = await server.get_tutorial_toc(tutorial_url=url)
    await server.get_tutorial_toc(tutorial_url=url)
    assert cached["total"] == 2
    assert calls == [url]

    pages[url] = TOC_HTML.replace(
        "</div></body></html>",
        '<a data-p="par" href="/python3/c.html">C</a></div></body></html>',
    )
    refreshed = await server.get_tutorial_toc(tutorial_url=url, refresh=True)
    assert refreshed["total"] == 3
    assert calls == [url, url]

    await server.get_tutorial_toc(tutorial_url=url)
    assert calls == [url, url]


@pytest.mark.anyio
async def test_content_cache_and_refresh(counted_fetch):
    pages, calls = counted_fetch
    url = "https://www.runoob.com/python3/python3-intro.html"
    pages[url] = CONTENT_HTML
    cached = await server.get_tutorial_content(url=url)
    await server.get_tutorial_content(url=url)
    assert cached["title"] == "第 1 章"
    assert calls == [url]

    pages[url] = CONTENT_HTML.replace("第 1 章", "第 2 章")
    refreshed = await server.get_tutorial_content(url=url, refresh=True)
    assert refreshed["title"] == "第 2 章"
    assert calls == [url, url]

    cached_after_refresh = await server.get_tutorial_content(url=url)
    assert cached_after_refresh["title"] == "第 2 章"
    assert calls == [url, url]
