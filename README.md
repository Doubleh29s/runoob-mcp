# runoob-mcp

一个可查询菜鸟教程的教程列表、章节目录和章节正文的 MCP Server。

## 安装

需要 Python 3.11 或更高版本：

```bash
python -m venv .venv
.venv/bin/pip install -e .
```

## 使用

服务通过 stdio 与 MCP Host 通信。在 Host 配置中添加：

```json
{
  "mcpServers": {
    "runoob-mcp": {
      "command": "/项目路径/.venv/bin/python",
      "args": ["-m", "runoob_mcp.server"],
      "cwd": "/项目路径"
    }
  }
}
```

提供的工具：

- `list_tutorials`：查询教程列表
- `get_tutorial_toc`：查询教程章节目录
- `get_tutorial_content`：获取章节正文

仅支持 `www.runoob.com` 域名下的页面。

## 测试

运行默认测试（使用本地 HTML 样本和模拟请求）：

```bash
.venv/bin/python -m pytest -q
```

可选运行真实网站链路测试；需要联网，审计结果保存到 `test-results/`：

```bash
RUN_LIVE_TESTS=1 PYTHONPATH=src .venv/bin/python -m pytest -q -m live
```
