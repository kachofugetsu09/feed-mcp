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

## 配套 Skills

仓库内带了两个可选 skill，建议随 `feed-mcp` 一起安装到 Akashic 工作区：

```text
┌─ feed-mcp/skills
│
├─ feed-manage
│  └─ 教 Akashic 何时调用 mcp_feed__feed_manage 和 mcp_feed__feed_query
│
└─ rsshub-route-finder
   └─ 帮用户把网页或 Twitter/X 账号转换成 RSS 链接
```

安装方式：

```bash
cp -r skills/feed-manage ~/.akashic/workspace/skills/
cp -r skills/rsshub-route-finder ~/.akashic/workspace/skills/
```

`rsshub-route-finder` 不强制要求本机运行 RSSHub。没有 RSSHub 时，它仍会识别网页自带 RSS/Atom 链接，并处理 Twitter/X 的 Nitter/xCancel 链接；只有需要自动匹配 Bilibili、GitHub 等 RSSHub 路由时，才需要配置 RSSHub。

如果 RSSHub 跑在远程机器或公开服务上，设置环境变量：

```bash
export RSSHUB_BASE="https://your-rsshub.example.com"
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
