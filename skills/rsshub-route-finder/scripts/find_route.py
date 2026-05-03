#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.9"
# dependencies = ["requests"]
# ///
from __future__ import annotations

import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import requests

RSSHUB_BASE = os.environ.get("RSSHUB_BASE", "http://localhost:1200").rstrip("/")
UA_BROWSER = "Mozilla/5.0"
UA_FRESHRSS = "FreshRSS/1.24.0"


class FeedLinkParser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.links: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "link":
            return
        data = {key.lower(): value or "" for key, value in attrs}
        rel = data.get("rel", "").lower()
        link_type = data.get("type", "").lower()
        if "alternate" not in rel:
            return
        if link_type not in {"application/rss+xml", "application/atom+xml", "application/feed+json"}:
            return
        href = data.get("href", "").strip()
        if not href:
            return
        title = data.get("title", "").strip() or link_type
        self.links.append((title, urljoin(self.base_url, href)))


def normalize_input(raw: str) -> str:
    text = raw.strip()
    if text.startswith("@"):
        return f"https://x.com/{text[1:]}"
    return text


def extract_x_username(value: str) -> str | None:
    text = value.strip()
    if text.startswith("@"):
        return text[1:].strip() or None
    parsed = urlparse(text)
    host = parsed.netloc.lower()
    if host not in {
        "x.com",
        "www.x.com",
        "twitter.com",
        "www.twitter.com",
        "mobile.x.com",
        "mobile.twitter.com",
    }:
        return None
    parts = [part for part in parsed.path.split("/") if part]
    if not parts:
        return None
    if parts[0].lower() in {"home", "explore", "search", "i", "intent", "share", "hashtag"}:
        return None
    return parts[0].lstrip("@") or None


def is_feed_text(text: str) -> bool:
    try:
        root = ET.fromstring(text.lstrip("\ufeff\r\n\t "))
    except ET.ParseError:
        return False
    tag = root.tag.lower()
    return tag.endswith("rss") or tag.endswith("feed")


def fetch_text(url: str, *, user_agent: str, timeout: int = 8) -> tuple[int, str]:
    resp = requests.get(
        url,
        timeout=timeout,
        headers={"User-Agent": user_agent, "Accept": "*/*"},
    )
    return resp.status_code, resp.text or ""


def verify_x_feed(username: str) -> int:
    nitter_url = f"https://nitter.net/{username}/rss"
    try:
        status, body = fetch_text(nitter_url, user_agent=UA_BROWSER)
        if status == 200 and "<item>" in body:
            print("Twitter/X RSS 可用")
            print(f"账号: @{username}")
            print(f"订阅链接: {nitter_url}")
            return 0
        if status == 404:
            print("未找到该 Twitter/X 账号，请检查用户名。")
            return 1
        print(f"Nitter 不可用，HTTP {status}，尝试 xCancel。")
    except requests.RequestException as exc:
        print(f"Nitter 请求失败: {exc}")

    xcancel_url = f"https://rss.xcancel.com/{username}/rss"
    try:
        _status, body = fetch_text(xcancel_url, user_agent=UA_FRESHRSS)
        lowered = body.lower()
        if "not yet whitelisted" in lowered:
            print("xCancel 拦截了当前客户端，无法使用该源。")
            return 1
        if "<item>" in body:
            print("Twitter/X RSS 可用")
            print(f"账号: @{username}")
            print(f"订阅链接: {xcancel_url}")
            return 0
        print("xCancel 返回内容中没有 RSS item，账号可能无公开内容或服务不可用。")
        return 1
    except requests.RequestException as exc:
        print(f"xCancel 请求失败: {exc}")
        return 1


def fetch_rsshub_json(path: str) -> dict | None:
    try:
        resp = requests.get(f"{RSSHUB_BASE}{path}", timeout=5)
        resp.raise_for_status()
        return resp.json()
    except (requests.RequestException, json.JSONDecodeError) as exc:
        print(f"RSSHub 不可用: {RSSHUB_BASE} ({exc})")
        return None


def extract_domain(url: str) -> str:
    domain = urlparse(url).netloc.lower()
    return domain[4:] if domain.startswith("www.") else domain


def match_rule(url: str, rules: dict) -> list[dict[str, str]]:
    parsed = urlparse(url)
    path = parsed.path.rstrip("/") or "/"
    domain = extract_domain(url)
    matches: list[dict[str, str]] = []

    for namespace, ns_data in rules.items():
        if str(namespace).startswith("_"):
            continue
        if namespace != domain and f"www.{namespace}" != domain:
            continue

        rule_rows = []
        if isinstance(ns_data, dict):
            for sub_key, sub_data in ns_data.items():
                if str(sub_key).startswith("_"):
                    continue
                if isinstance(sub_data, list):
                    rule_rows.extend(sub_data)
        elif isinstance(ns_data, list):
            rule_rows = ns_data

        for rule in rule_rows:
            if not isinstance(rule, dict):
                continue
            target = str(rule.get("target") or "")
            if not target:
                continue
            for source_pattern in rule.get("source") or []:
                matched_route = build_route(path, str(source_pattern), target)
                if matched_route:
                    matches.append(
                        {
                            "namespace": str(namespace),
                            "route": matched_route,
                            "docs": str(rule.get("docs") or ""),
                        }
                    )
    return matches


def build_route(path: str, source_pattern: str, target: str) -> str | None:
    pattern = source_pattern if source_pattern.startswith("/") else f"/{source_pattern}"
    regex_parts: list[str] = []
    param_names: list[str] = []
    for segment in pattern.split("/")[1:]:
        if segment.startswith(":"):
            param_names.append(segment[1:])
            regex_parts.append(r"([^/]+)")
        elif segment == "*":
            regex_parts.append(r".*")
        else:
            regex_parts.append(re.escape(segment))
    regex = "^/$" if not regex_parts else "^/" + "/".join(regex_parts) + "$"
    match = re.match(regex, path)
    if not match:
        return None
    route = target
    for key, value in dict(zip(param_names, match.groups())).items():
        route = route.replace(f":{key}", value)
    return route


def print_page_feed_links(url: str) -> bool:
    try:
        status, body = fetch_text(url, user_agent=UA_BROWSER)
    except requests.RequestException as exc:
        print(f"网页请求失败: {exc}")
        return False
    if status >= 400:
        print(f"网页请求失败: HTTP {status}")
        return False
    if is_feed_text(body):
        print("输入本身就是 RSS/Atom feed。")
        print(f"订阅链接: {url}")
        return True
    parser = FeedLinkParser(url)
    parser.feed(body)
    if not parser.links:
        return False
    print(f"发现 {len(parser.links)} 个页面自带 RSS/Atom 链接:")
    for title, href in parser.links:
        print(f"- {title}: {href}")
    return True


def main() -> int:
    if len(sys.argv) < 2:
        print("用法: python find_route.py <URL 或 @username>")
        return 1

    raw = sys.argv[1]
    username = extract_x_username(raw)
    if username:
        return verify_x_feed(username)

    url = normalize_input(raw)
    if not urlparse(url).scheme:
        print("请输入完整 URL，或输入 Twitter/X 账号。")
        return 1

    if print_page_feed_links(url):
        return 0

    rules = fetch_rsshub_json("/api/radar/rules")
    if rules is None:
        print("未发现页面自带 RSS/Atom 链接。")
        print("当前机器没有可用 RSSHub，无法自动匹配该网站路由。")
        print("可设置 RSSHUB_BASE 指向本地或远程 RSSHub 后重试。")
        return 0

    matches = match_rule(url, rules)
    if not matches:
        print("未找到匹配的 RSSHub 路由。")
        print(f"可访问 {RSSHUB_BASE}/api/namespace 手动确认该网站是否受支持。")
        return 0

    print(f"找到 {len(matches)} 个 RSSHub 路由:")
    for idx, item in enumerate(matches, start=1):
        print(f"[{idx}] 来源: {item['namespace']}")
        print(f"    文档: {item['docs']}")
        print(f"    路由: {item['route']}")
        print(f"    订阅链接: {RSSHUB_BASE}{item['route']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
