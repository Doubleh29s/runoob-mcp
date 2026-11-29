"""Default configuration (可由环境变量覆盖的部分留待后续迭代)."""

from dataclasses import dataclass

BASE_URL = "https://www.runoob.com/"
ALLOWED_HOST = "www.runoob.com"
USER_AGENT = "runoob-mcp/0.1 (+local learning tool; read-only)"


@dataclass(frozen=True)
class Settings:
    connect_timeout: float = 5.0
    read_timeout: float = 15.0
    max_redirects: int = 3
    max_html_bytes: int = 2 * 1024 * 1024
    homepage_ttl: float = 6 * 3600
    content_ttl: float = 3600
    cache_max_entries: int = 128
    default_max_chars: int = 12000
    max_chars_limit: int = 30000


SETTINGS = Settings()
