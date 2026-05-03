from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import feed_backend


def _write_config(tmp_path: Path) -> Path:
    config_path = tmp_path / "feed_mcp.json"
    config_path.write_text(
        (
            "{"
            f'"db_path": "{(tmp_path / "feed_mcp.sqlite3").as_posix()}",'
            '"poll_ttl_seconds": 1800,'
            '"content_ack_ttl_hours": 48,'
            '"item_retention_hours": 72,'
            '"general_item_retention_hours": 168,'
            '"proactive_published_within_hours": 36,'
            '"max_items_per_source": 100,'
            '"max_content_events": 50'
            "}"
        ),
        encoding="utf-8",
    )
    return config_path


def _setup_paths(monkeypatch, tmp_path: Path) -> tuple[Path, Path]:
    config_path = _write_config(tmp_path)
    score_path = tmp_path / "source_scores.json"
    monkeypatch.setattr(feed_backend, "_config_path", lambda: config_path)
    monkeypatch.setattr(feed_backend, "_poll_rows", lambda *args, **kwargs: None)
    return config_path, score_path


def _insert_source(conn, source_id: str, name: str) -> None:
    now = datetime.now(UTC).isoformat()
    conn.execute(
        """
        INSERT INTO sources (id, type, name, url, note, enabled, poll_interval_seconds, added_at, updated_at)
        VALUES (?, ?, ?, ?, NULL, 1, 1800, ?, ?)
        """,
        (source_id, "rss", name, f"https://example.com/{source_id}.xml", now, now),
    )


def _insert_item(
    conn,
    *,
    event_id: str,
    source_id: str,
    source_name: str,
    title: str,
    published_at: datetime | None,
    first_seen_at: datetime,
) -> None:
    # 1. 写入最小 item 数据，模拟 feed 已抓到的内容。
    published_text = published_at.isoformat() if published_at else None
    first_seen_text = first_seen_at.isoformat()
    # 2. emitted_at 保持空，符合 proactive 拉取前状态。
    conn.execute(
        """
        INSERT INTO items (
            event_id, source_id, source_name, source_type, title, content, url,
            author, published_at, first_seen_at, last_seen_at, emitted_at, content_hash
        ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, NULL, ?)
        """,
        (
            event_id,
            source_id,
            source_name,
            "rss",
            title,
            f"{title} content",
            f"https://example.com/{event_id}",
            published_text,
            first_seen_text,
            first_seen_text,
            f"hash-{event_id}",
        ),
    )


def _load_conn(tmp_path: Path):
    cfg = feed_backend.load_config()
    conn = feed_backend._connect(cfg)
    return cfg, conn


def test_get_proactive_events_returns_recent_unacked_items_only(monkeypatch, tmp_path):
    _setup_paths(monkeypatch, tmp_path)
    cfg, conn = _load_conn(tmp_path)
    now = datetime.now(UTC)
    _insert_source(conn, "s1", "Source 1")
    _insert_item(
        conn,
        event_id="recent",
        source_id="s1",
        source_name="Source 1",
        title="Recent",
        published_at=now - timedelta(hours=1),
        first_seen_at=now - timedelta(hours=1),
    )
    _insert_item(
        conn,
        event_id="old",
        source_id="s1",
        source_name="Source 1",
        title="Old",
        published_at=now - timedelta(hours=48),
        first_seen_at=now - timedelta(hours=48),
    )
    conn.execute(
        "INSERT INTO acked_items (event_id, acked_at, expires_at) VALUES (?, ?, ?)",
        ("recent", now.isoformat(), (now + timedelta(hours=12)).isoformat()),
    )
    conn.commit()
    conn.close()

    events = feed_backend.get_proactive_events()

    assert events == []


def test_get_proactive_events_keeps_desc_order(monkeypatch, tmp_path):
    _setup_paths(monkeypatch, tmp_path)
    cfg, conn = _load_conn(tmp_path)
    now = datetime.now(UTC)
    _insert_source(conn, "s1", "Source 1")
    _insert_item(
        conn,
        event_id="older",
        source_id="s1",
        source_name="Source 1",
        title="Older",
        published_at=now - timedelta(hours=3),
        first_seen_at=now - timedelta(hours=3),
    )
    _insert_item(
        conn,
        event_id="newer",
        source_id="s1",
        source_name="Source 1",
        title="Newer",
        published_at=now - timedelta(hours=1),
        first_seen_at=now - timedelta(hours=1),
    )
    conn.commit()
    conn.close()

    events = feed_backend.get_proactive_events()

    assert [item["event_id"] for item in events] == ["newer", "older"]


def test_get_proactive_events_does_not_depend_on_source_scores_file(monkeypatch, tmp_path):
    _, score_path = _setup_paths(monkeypatch, tmp_path)
    cfg, conn = _load_conn(tmp_path)
    now = datetime.now(UTC)
    _insert_source(conn, "s1", "Alpha")
    _insert_source(conn, "s2", "Beta")
    _insert_item(
        conn,
        event_id="evt-1",
        source_id="s1",
        source_name="Alpha",
        title="Alpha item",
        published_at=now - timedelta(hours=1),
        first_seen_at=now - timedelta(hours=1),
    )
    _insert_item(
        conn,
        event_id="evt-2",
        source_id="s2",
        source_name="Beta",
        title="Beta item",
        published_at=now - timedelta(hours=2),
        first_seen_at=now - timedelta(hours=2),
    )
    conn.commit()
    conn.close()
    if score_path.exists():
        score_path.unlink()

    events = feed_backend.get_proactive_events()

    assert [item["event_id"] for item in events] == ["evt-1", "evt-2"]


def test_subscribe_unsubscribe_do_not_touch_source_scores(monkeypatch, tmp_path):
    _, score_path = _setup_paths(monkeypatch, tmp_path)

    result = feed_backend.feed_manage(
        "subscribe",
        name="Test Feed",
        url="https://example.com/rss.xml",
    )
    assert "已订阅" in result
    assert not score_path.exists()

    result = feed_backend.feed_manage("unsubscribe", name="Test Feed")
    assert "已取消订阅" in result
    assert not score_path.exists()


def test_unsubscribe_deletes_source_history(monkeypatch, tmp_path):
    _setup_paths(monkeypatch, tmp_path)
    _, conn = _load_conn(tmp_path)
    now = datetime.now(UTC)
    _insert_source(conn, "s1", "LinuxDo")
    _insert_item(
        conn,
        event_id="evt-1",
        source_id="s1",
        source_name="LinuxDo",
        title="LinuxDo item",
        published_at=now - timedelta(hours=1),
        first_seen_at=now - timedelta(hours=1),
    )
    conn.execute(
        "INSERT INTO acked_items (event_id, acked_at, expires_at) VALUES (?, ?, ?)",
        ("evt-1", now.isoformat(), (now + timedelta(hours=12)).isoformat()),
    )
    conn.execute(
        "INSERT INTO poll_state (source_id, last_polled_at, last_success_at, last_error) VALUES (?, ?, ?, NULL)",
        ("s1", now.isoformat(), now.isoformat()),
    )
    conn.commit()
    conn.close()

    result = feed_backend.feed_manage("unsubscribe", name="LinuxDo")

    assert "已取消订阅" in result
    assert "已清理 1 条历史内容，1 条 ack 记录" in result

    _, conn = _load_conn(tmp_path)
    assert conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM acked_items").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM poll_state").fetchone()[0] == 0
    conn.close()


def test_normalize_x_source_url_uses_nitter_rss():
    assert (
        feed_backend._normalize_source_url("https://x.com/OpenAI")
        == "https://nitter.net/OpenAI/rss"
    )
    assert (
        feed_backend._normalize_source_url("https://twitter.com/OpenAI/status/123456")
        == "https://nitter.net/OpenAI/rss"
    )


def test_canonical_item_key_supports_nitter_status_url():
    key = feed_backend._canonical_item_key("https://nitter.net/OpenAI/status/123456#m")
    assert key == "xstatus:123456"


def test_normalize_item_url_rewrites_xcancel_status_to_nitter():
    assert (
        feed_backend._normalize_item_url("https://xcancel.com/OpenAI/status/123456#m")
        == "https://nitter.net/OpenAI/status/123456#m"
    )
