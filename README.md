# feed-mcp

一个本地 stdio MCP Server，用 sqlite 管理 RSS/Atom 订阅源，并向 MCP 客户端暴露订阅管理、内容查询和主动推送轮询工具。

## 安装

```bash
git clone <your-feed-mcp-repo>
cd feed-mcp
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp feed_mcp.example.json feed_mcp.json
```

## 直接启动

```bash
.venv/bin/python run_mcp.py
```

## Akashic 注册示例

把下面内容加入 `~/.akashic/workspace/mcp_servers.json`，路径按实际 clone 位置修改。

```json
{
  "servers": {
    "feed": {
      "command": [
        "/home/user/.akashic/workspace/mcp/feed-mcp/.venv/bin/python",
        "/home/user/.akashic/workspace/mcp/feed-mcp/run_mcp.py"
      ],
      "cwd": "/home/user/.akashic/workspace/mcp/feed-mcp"
    }
  }
}
```

如果要让 Akashic proactive 轮询 feed 内容，还需要在 `~/.akashic/workspace/proactive_sources.json` 增加：

```json
{
  "sources": [
    {
      "server": "feed",
      "channel": "content",
      "get_tool": "get_proactive_events",
      "ack_tool": "acknowledge_events",
      "poll_tool": "poll_feeds",
      "enabled": true
    }
  ]
}
```

## 工具

```text
┌─ feed-mcp
│
├─ feed_manage
│  ├─ list
│  ├─ subscribe
│  └─ unsubscribe
│
├─ feed_query
│  ├─ latest
│  ├─ search
│  ├─ summary
│  └─ catalog
│
└─ proactive
   ├─ poll_feeds
   ├─ get_proactive_events
   └─ acknowledge_events
```

运行期文件不会提交：`feed_mcp.json`、sqlite 数据库、日志、缓存和虚拟环境都已写入 `.gitignore`。

## 测试

```bash
pytest
```
