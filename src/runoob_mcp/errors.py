"""可读的工具错误类型。"""


class RunoobError(Exception):
    """所有可恢复的工具错误基类，消息直接返回给 MCP Host / 模型。"""


class InvalidInput(RunoobError):
    """参数错误：非法 URL、非允许域名等。"""


class UpstreamUnavailable(RunoobError):
    """超时、DNS、TLS、5xx 等可重试错误。"""


class NotFound(RunoobError):
    """HTTP 404。"""


class Blocked(RunoobError):
    """HTTP 403/429 或 challenge 页：停止访问，不重试。"""


class StructureChanged(RunoobError):
    """HTTP 200 但选择器无结果，站点结构可能已变化。"""
