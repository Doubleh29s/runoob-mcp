"""纯 HTML 解析：不发网络请求。"""

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from .config import ALLOWED_HOST
from .errors import StructureChanged

_MAX_DESC = 120
_BLOCK_NOISE = ("script", "style", "form", "button", "iframe", "noscript", "nav")
_NOISE_SELECTORS = (
    "script, style, form, button, iframe, noscript, nav, "
    ".tryitbtn, .run-btn, .example-btn, .share, #share_code, #respond, "
    "#commentform, .comment-respond"
)


@dataclass
class Tutorial:
    category: str
    title: str
    description: str
    url: str


@dataclass
class ImageRef:
    index: int
    url: str
    alt: str
    context: str


@dataclass
class Chapter:
    title: str
    url: str
    order: int


@dataclass
class Content:
    title: str
    markdown: str
    images: list[ImageRef] = field(default_factory=list)


def _clean_text(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _clean_title(s: str) -> str:
    """去掉首页 h4 外层的【】装饰。"""
    return _clean_text(s).strip("【】").strip()


def _is_allowed(url: str) -> bool:
    p = urlsplit(url)
    return p.scheme == "https" and p.hostname == ALLOWED_HOST


# ---------------------------------------------------------------- 首页索引


def parse_homepage(html: str, base_url: str) -> list[Tutorial]:
    soup = BeautifulSoup(html, "html.parser")
    containers = soup.select(".codelist")
    if not containers:
        raise StructureChanged("首页未找到 .codelist 分类容器，站点结构可能已变化")

    result: list[Tutorial] = []
    seen: set[str] = set()
    for box in containers:
        h2 = box.find("h2")
        category = _clean_text(h2.get_text(" ")) if h2 else ""
        for a in box.select("a.item-top[href]"):
            url = urljoin(base_url, a["href"])
            if not _is_allowed(url) or url in seen:
                continue
            h4 = a.find("h4")
            title = _clean_title(h4.get_text(" ")) if h4 else ""
            if not title:
                continue
            seen.add(url)
            full = _clean_text(a.get_text(" "))
            desc = full.replace(_clean_text(h4.get_text(" ")), "", 1).strip() if h4 else full
            result.append(
                Tutorial(
                    category=category,
                    title=title,
                    description=desc[:_MAX_DESC],
                    url=url,
                )
            )
    if not result:
        raise StructureChanged("首页分类容器存在，但未解析到任何教程链接")
    return result


# ---------------------------------------------------------------- 目录页


# (选择器, 是否要求链接与教程页同目录)。顺序即优先级：
# 现代模板用 data-p="par"；旧式专题页（如 /w3cnote/android-*）的目录在 .cate-list 中，
# 且不在 #leftcolumn 内（与实施说明略有出入，已在 README 记录）。
_TOC_SELECTORS: tuple[tuple[str, bool], ...] = (
    ("#leftcolumn a[data-p='par'][href]", False),
    ("#leftcolumn a[data-id][href]", False),
    (".sidebar-box.cate-list a[data-id][href]", True),
    (".cate-list a[data-id][href]", True),
)


def _same_directory(urls: list[str], tutorial_url: str) -> bool:
    """回退选择器可能命中站内其他导航列表，用目录一致性做兜底校验。"""
    base_dir = urlsplit(tutorial_url).path.rsplit("/", 1)[0]
    if not urls:
        return False
    same = sum(1 for u in urls if urlsplit(u).path.rsplit("/", 1)[0] == base_dir)
    return same / len(urls) >= 0.6


def _chapters_from(anchors: list[Tag], tutorial_url: str) -> list[Chapter]:
    chapters: list[Chapter] = []
    seen: set[str] = set()
    for a in anchors:
        url = urljoin(tutorial_url, a["href"])
        if not _is_allowed(url) or url in seen:
            continue
        title = _clean_text(a.get_text(" "))
        if not title:
            continue
        seen.add(url)
        chapters.append(Chapter(title=title, url=url, order=len(chapters) + 1))
    return chapters


def parse_toc(html: str, tutorial_url: str) -> tuple[str, list[Chapter]]:
    soup = BeautifulSoup(html, "html.parser")
    tried: list[str] = []
    for selector, require_same_dir in _TOC_SELECTORS:
        tried.append(selector)
        anchors = soup.select(selector)
        if not anchors:
            continue
        chapters = _chapters_from(anchors, tutorial_url)
        if not chapters:
            continue
        urls = [c.url for c in chapters]
        if require_same_dir and not _same_directory(urls, tutorial_url):
            raise StructureChanged(
                f"目录选择器 {selector} 命中的链接与教程页不在同一目录，"
                f"可能是站内其他导航列表，已拒绝返回：{tutorial_url}"
            )
        return _tutorial_title(soup), chapters
    raise StructureChanged(
        "未找到教程目录，已尝试选择器：" + " | ".join(tried) + "。站点结构可能已变化"
    )


# ---------------------------------------------------------------- 正文页


def _tutorial_title(soup: BeautifulSoup) -> str:
    h1 = soup.select_one("#content h1") or soup.select_one(".article .article-heading h2")
    if h1:
        return _clean_text(h1.get_text(" "))
    if soup.title and soup.title.string:
        return _clean_text(soup.title.string.split("|")[0])
    return ""


def _inline(node: Tag, base_url: str) -> str:
    """把行内元素渲染为 Markdown 片段，保留 code / strong / 链接。"""
    parts: list[str] = []
    for child in node.children:
        if not isinstance(child, Tag):
            parts.append(str(child))
            continue
        name = child.name
        if name == "br":
            parts.append(" ")
        elif name == "code":
            parts.append(f"`{child.get_text()}`")
        elif name in ("strong", "b"):
            parts.append(f"**{_clean_text(child.get_text(' '))}**")
        elif name in ("em", "i"):
            parts.append(f"*{_clean_text(child.get_text(' '))}*")
        elif name == "a":
            href = urljoin(base_url, child.get("href") or "")
            text = _clean_text(child.get_text(" "))
            parts.append(f"[{text}]({href})" if href and _is_allowed(href) else text)
        elif name in _BLOCK_NOISE:
            continue
        else:
            parts.append(_inline(child, base_url))
    return "".join(parts)


def _img_url(img: Tag, base_url: str) -> str | None:
    for attr in ("src", "data-src", "data-original"):
        value = img.get(attr)
        if value and value.strip():
            return urljoin(base_url, value.strip())
    srcset = img.get("srcset")
    if srcset:
        first = srcset.split(",")[0].strip().split(" ")[0]
        if first:
            return urljoin(base_url, first)
    return None


def _emit_image(img: Tag, out: list[str], images: list[ImageRef], base_url: str) -> None:
    url = _img_url(img, base_url)
    if not url or not _is_allowed(url):
        return
    index = len(images) + 1
    alt = _clean_text(img.get("alt") or "")
    label = alt or f"图片 {index}"
    images.append(ImageRef(index=index, url=url, alt=alt, context=""))
    out.append(f"![{label}]({url})")


def _render(node: Tag, out: list[str], images: list[ImageRef], base_url: str) -> None:
    for child in node.children:
        if not isinstance(child, Tag):
            text = str(child).strip()
            if text:
                out.append(text)
            continue
        name = child.name
        if name in _BLOCK_NOISE:
            continue
        if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            text = _clean_text(child.get_text(" "))
            if text:
                out.append(f"\n{'#' * int(name[1])} {text}\n")
        elif name == "hr":
            out.append("\n---\n")
        elif name == "pre" or "example_code" in (child.get("class") or []):
            out.append(f"\n```\n{child.get_text().strip(chr(10))}\n```\n")
        elif name == "img":
            _emit_image(child, out, images, base_url)
        elif name in ("ul", "ol"):
            items = child.find_all("li", recursive=False)
            for i, li in enumerate(items, 1):
                bullet = "-" if name == "ul" else f"{i}."
                if li.find("img"):
                    _render(li, out, images, base_url)
                text = _clean_text(_inline(li, base_url))
                if text:
                    out.append(f"{bullet} {text}")
            out.append("")
        elif name == "blockquote":
            quote = _clean_text(_inline(child, base_url))
            if quote:
                out.append("> " + quote + "\n")
        elif name in ("p", "div", "section", "article", "figure", "table", "tr", "li", "dd"):
            if child.find("img") or child.find(["div", "ul", "ol", "pre", "blockquote", "table"]):
                _render(child, out, images, base_url)
                out.append("")
            else:
                text = _clean_text(_inline(child, base_url))
                if text:
                    out.append(text + "\n")
        else:
            _render(child, out, images, base_url)


def parse_content(html: str, page_url: str) -> Content:
    soup = BeautifulSoup(html, "html.parser")
    root = soup.select_one("#content") or soup.select_one(".article .article-body")
    if root is None:
        raise StructureChanged("未找到正文容器（#content 或 .article-body），站点结构可能已变化")

    for node in root.select(_NOISE_SELECTORS):
        node.decompose()

    out: list[str] = []
    images: list[ImageRef] = []
    _render(root, out, images, page_url)

    markdown = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    if not markdown:
        raise StructureChanged(f"正文为空，无法解析：{page_url}")

    lines = markdown.split("\n")
    for ref in images:
        marker = f"]({ref.url})"
        for i, line in enumerate(lines):
            if marker in line:
                ref.context = next(
                    (lines[j].strip() for j in range(i - 1, -1, -1) if lines[j].strip()), ""
                )[:200]
                break

    return Content(title=_tutorial_title(soup), markdown=markdown, images=images)
