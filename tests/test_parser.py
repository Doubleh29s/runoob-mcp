from pathlib import Path

import pytest

from runoob_mcp import parser
from runoob_mcp.errors import StructureChanged

FIX = Path(__file__).parent / "fixtures"
HOME = "https://www.runoob.com/"
PY_TUT = "https://www.runoob.com/python3/python3-tutorial.html"
PY_CH = "https://www.runoob.com/python3/python3-intro.html"
AND_TUT = "https://www.runoob.com/w3cnote/android-tutorial-intro.html"


def _read(name: str) -> str:
    return (FIX / f"{name}.html").read_text(encoding="utf-8")


def test_homepage_dedup_and_categories():
    items = parser.parse_homepage(_read("homepage"), HOME)
    assert len(items) > 50
    urls = [t.url for t in items]
    assert len(urls) == len(set(urls))
    assert all(u.startswith("https://www.runoob.com/") for u in urls)
    assert all(t.title and t.category for t in items)
    assert any(t.url == PY_TUT for t in items)


def test_homepage_structure_changed():
    with pytest.raises(StructureChanged):
        parser.parse_homepage("<html><body>nothing</body></html>", HOME)


def test_toc_python_par_selector():
    title, chapters = parser.parse_toc(_read("python_tutorial"), PY_TUT)
    assert title
    assert len(chapters) == 55
    assert [c.order for c in chapters] == list(range(1, 56))
    assert all(c.url.startswith("https://www.runoob.com/") for c in chapters)


def test_toc_android_cate_list_fallback():
    title, chapters = parser.parse_toc(_read("android_tutorial"), AND_TUT)
    assert title
    assert len(chapters) == 156
    assert all(c.url.startswith("https://www.runoob.com/w3cnote/") for c in chapters)
    assert [c.order for c in chapters[:3]] == [1, 2, 3]


def test_toc_fallback_rejects_foreign_directory():
    html = (
        '<html><body><div class="cate-list">'
        + "".join(f'<a data-id="{i}" href="/other/page-{i}.html">chapter {i}</a>' for i in range(5))
        + "</div></body></html>"
    )
    with pytest.raises(StructureChanged):
        parser.parse_toc(html, PY_TUT)


def test_toc_no_container_raises():
    with pytest.raises(StructureChanged):
        parser.parse_toc("<html></html>", PY_TUT)


def test_content_chapter():
    c = parser.parse_content(_read("python_chapter"), PY_CH)
    assert c.title == "Python3 简介"
    assert "# " in c.markdown or "## " in c.markdown
    assert len(c.images) >= 2
    assert all(im.url.startswith("https://") for im in c.images)
    # 图片以 Markdown 链接占位，原位置保留
    assert c.images[0].url in c.markdown


def test_content_android_fallback():
    c = parser.parse_content(_read("android_tutorial"), AND_TUT)
    assert c.markdown
    assert c.images


def test_img_protocol_relative_and_order():
    html = (
        '<html><body><div id="content"><h1>T</h1>'
        '<p>前文</p><img src="//www.runoob.com/a.png" alt="">'
        '<p>后文</p><img data-src="/b.png" alt="B"></div></body></html>'
    )
    c = parser.parse_content(html, PY_CH)
    assert [i.url for i in c.images] == [
        "https://www.runoob.com/a.png",
        "https://www.runoob.com/b.png",
    ]
    assert c.images[0].alt == ""
    assert "![图片 1](https://www.runoob.com/a.png)" in c.markdown
    assert "![B](https://www.runoob.com/b.png)" in c.markdown
    assert c.markdown.index("前文") < c.markdown.index("a.png") < c.markdown.index("后文")


def test_example_code_preserved_and_buttons_removed():
    html = (
        '<html><body><div id="content"><h1>T</h1>'
        '<div class="example"><div class="example_code">print("hi")\n  x = 1</div>'
        '<a class="tryitbtn" href="/try">尝试一下 »</a></div>'
        '<pre>a = 1</pre>'
        '<button>运行实例</button></div></body></html>'
    )
    c = parser.parse_content(html, PY_CH)
    assert 'print("hi")' in c.markdown
    assert "  x = 1" in c.markdown
    assert "a = 1" in c.markdown
    assert "运行实例" not in c.markdown
    assert "尝试一下" not in c.markdown


def test_inline_code_preserved_in_paragraph():
    html = (
        '<html><body><div id="content"><h1>T</h1>'
        '<p>使用 <code>print()</code> 输出，参见 <a href="/python3/x.html">链接</a></p>'
        '<p>外链 <a href="https://evil.test/">坏链接</a></p></div></body></html>'
    )
    md = parser.parse_content(html, PY_CH).markdown
    assert "`print()`" in md
    assert "[链接](https://www.runoob.com/python3/x.html)" in md
    assert "evil.test" not in md
    assert "坏链接" in md


def test_content_empty_raises():
    with pytest.raises(StructureChanged):
        parser.parse_content('<html><body><div id="content"></div></body></html>', PY_CH)
