"""MCP server 入口：3 个只读工具，stdio 传输。stdout 仅用于协议消息。"""

import logging
import sys
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from . import parser
from .cache import TTLCache
from .config import BASE_URL, SETTINGS
from .errors import InvalidInput
from .fetcher import check_url, fetch_html, make_client

logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("runoob_mcp")

mcp = FastMCP("runoob-mcp")
_cache = TTLCache(SETTINGS.cache_max_entries)
_READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=True)


async def _homepage(refresh: bool) -> list[parser.Tutorial]:
    key = "homepage"
    if not refresh:
        hit = _cache.get(key)
        if hit is not None:
            return hit
    async with make_client() as client:
        final_url, html = await fetch_html(client, BASE_URL)
    items = parser.parse_homepage(html, final_url)
    _cache.set(key, items, SETTINGS.homepage_ttl)
    return items


@mcp.tool(
    name="list_tutorials",
    description=(
        "列出 runoob.com 首页的全部教程（标题、简介、URL、分类），可按分类过滤与分页。"
        "仅访问 https://www.runoob.com/ 首页。分类不存在时返回可用分类列表。"
    ),
    annotations=_READ_ONLY,
)
async def list_tutorials(
    category: Annotated[str | None, Field(description="分类名称，精确匹配（忽略首尾空白）；缺省为全部")] = None,
    limit: Annotated[int, Field(ge=1, le=200, description="每页条数 1–200")] = 100,
    offset: Annotated[int, Field(ge=0, description="起始偏移，>= 0")] = 0,
    refresh: Annotated[bool, Field(description="为 true 时绕过缓存重新抓取首页")] = False,
) -> dict:
    items = await _homepage(refresh)

    categories = list(dict.fromkeys(t.category for t in items))
    if category is not None:
        wanted = category.strip()
        if wanted not in categories:
            raise InvalidInput(f"分类不存在：{wanted!r}。可用分类：{categories}")
        items = [t for t in items if t.category == wanted]

    page = items[offset : offset + limit]
    return {
        "category": category.strip() if category else None,
        "items": [
            {"title": t.title, "description": t.description, "url": t.url, "category": t.category}
            for t in page
        ],
        "total": len(items),
        "offset": offset,
        "limit": limit,
        "has_more": offset + limit < len(items),
        "source_url": BASE_URL,
    }


@mcp.tool(
    name="get_tutorial_toc",
    description=(
        "获取指定教程入口页的章节目录（标题、URL、顺序）。"
        "tutorial_url 必须是 https://www.runoob.com/ 下的地址，建议取自 list_tutorials 的结果。"
    ),
    annotations=_READ_ONLY,
)
async def get_tutorial_toc(
    tutorial_url: Annotated[str, Field(description="教程入口页 URL，需为 https://www.runoob.com/ 下的地址")],
    refresh: Annotated[bool, Field(description="为 true 时绕过缓存重新抓取")] = False,
) -> dict:
    url = check_url(tutorial_url)
    key = f"toc:{url}"
    result = None if refresh else _cache.get(key)
    if result is None:
        async with make_client() as client:
            final_url, html = await fetch_html(client, url)
        title, chapters = parser.parse_toc(html, final_url)
        result = {
            "tutorial_title": title,
            "tutorial_url": final_url,
            "items": [
                {"title": c.title, "url": c.url, "order": c.order}
                for c in chapters
            ],
            "total": len(chapters),
            "source_url": final_url,
        }
        _cache.set(key, result, SETTINGS.content_ttl)
    return result


@mcp.tool(
    name="get_tutorial_content",
    description=(
        "获取单个章节的正文（Markdown，代码保留原文），返回来源 URL。"
        "仅访问 www.runoob.com；图片以 Markdown 链接返回（image_mode=links），不下载图片。"
        "超过 max_chars 时截断并设置 truncated=true。"
    ),
    annotations=_READ_ONLY,
)
async def get_tutorial_content(
    url: Annotated[str, Field(description="章节页 URL，需为 https://www.runoob.com/ 下的地址")],
    max_chars: Annotated[
        int, Field(ge=1, le=SETTINGS.max_chars_limit, description="正文最大字符数 1–30000，默认 12000")
    ] = SETTINGS.default_max_chars,
    image_mode: Annotated[
        str, Field(pattern="^(links|inline)$", description="links（默认）仅返回图片链接；inline 暂未实现，等同 links")
    ] = "links",
    refresh: Annotated[bool, Field(description="为 true 时绕过缓存重新抓取")] = False,
) -> dict:
    page_url = check_url(url)
    key = f"content:{page_url}"
    cached = None if refresh else _cache.get(key)
    if cached is None:
        async with make_client() as client:
            final_url, html = await fetch_html(client, page_url)
        content = parser.parse_content(html, final_url)
        cached = {"final_url": final_url, "content": content}
        _cache.set(key, cached, SETTINGS.content_ttl)

    content = cached["content"]
    text = content.markdown
    truncated = len(text) > max_chars
    if truncated:
        text = text[:max_chars].rstrip() + f"\n\n[内容已截断：仅显示前 {max_chars} 字符，共 {len(content.markdown)} 字符]"

    images = [
        {
            "index": im.index,
            "url": im.url,
            "alt": im.alt,
            "context": im.context,
            "mime_type": None,
            "inline_returned": False,
            "omitted_reason": "image_mode=links" if image_mode == "links" else "inline 暂未实现",
        }
        for im in content.images
    ]
    return {
        "title": content.title,
        "url": cached["final_url"],
        "content_markdown": text,
        "images": images,
        "truncated": truncated,
        "source_url": cached["final_url"],
    }


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
