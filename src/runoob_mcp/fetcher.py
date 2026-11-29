"""安全 HTTP 获取：仅 https + www.runoob.com，逐跳校验重定向，限制大小与类型。"""

import logging
from urllib.parse import urljoin, urlsplit

import httpx

from .config import ALLOWED_HOST, SETTINGS, USER_AGENT
from .errors import Blocked, InvalidInput, NotFound, UpstreamUnavailable

log = logging.getLogger(__name__)


def check_url(url: str) -> str:
    """校验 URL 为 https://www.runoob.com/...，返回规范化后的字符串。"""
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or parts.hostname != ALLOWED_HOST:
        raise InvalidInput(f"URL 必须是 https://{ALLOWED_HOST}/ 下的地址：{url}")
    if parts.port not in (None, 443):
        raise InvalidInput(f"不允许非标准端口：{url}")
    return parts._replace(fragment="").geturl()


async def fetch_html(client: httpx.AsyncClient, url: str) -> tuple[str, str]:
    """获取 HTML，返回 (最终 URL, 文本)。"""
    current = check_url(url)
    for _ in range(SETTINGS.max_redirects + 1):
        try:
            async with client.stream("GET", current, follow_redirects=False) as resp:
                status = resp.status_code
                if status in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("location")
                    if not loc:
                        raise UpstreamUnavailable(f"重定向缺少 Location：{current}")
                    current = check_url(urljoin(current, loc))
                    continue
                if status == 404:
                    raise NotFound(f"页面不存在或已移除：{current}")
                if status in (403, 429):
                    raise Blocked(f"上游拒绝访问（HTTP {status}），已停止请求：{current}")
                if status >= 500:
                    raise UpstreamUnavailable(f"上游暂时错误（HTTP {status}）：{current}")
                if status != 200:
                    raise UpstreamUnavailable(f"非预期状态码 HTTP {status}：{current}")

                ctype = resp.headers.get("content-type", "")
                if "text/html" not in ctype:
                    raise UpstreamUnavailable(f"非 HTML 响应（{ctype}）：{current}")

                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > SETTINGS.max_html_bytes:
                        raise UpstreamUnavailable(f"响应超过大小上限：{current}")
                encoding = resp.encoding or "utf-8"
                return current, bytes(body).decode(encoding, errors="replace")
        except httpx.TimeoutException as e:
            raise UpstreamUnavailable(f"请求超时：{current}") from e
        except httpx.TransportError as e:
            raise UpstreamUnavailable(f"网络错误（DNS/TLS/连接）：{current}") from e
    raise UpstreamUnavailable(f"重定向次数超过上限：{url}")


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
        timeout=httpx.Timeout(SETTINGS.read_timeout, connect=SETTINGS.connect_timeout),
    )
