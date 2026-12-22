"""Telegram 链接识别与解析：t.me/xxx、t.me/+hash、t.me/joinchat/hash。

只识别 Telegram 自己的链接，避免把普通网址和 @用户名 当成群邀请处理。
"""
from __future__ import annotations

import re

LINK_RE = re.compile(
    r"(?:https?://)?(?:t|telegram)\.me/(?:joinchat/|\+)?[A-Za-z0-9_+\-]{4,}",
    re.I)

_TRAILING = ".,;:!?)]}，。；：！？）】"


def find_links(text: str) -> list[tuple[int, int, str]]:
    """返回 [(起, 止, 原文)]，已去掉句尾标点。"""
    out: list[tuple[int, int, str]] = []
    for m in LINK_RE.finditer(text or ""):
        raw = m.group(0).rstrip(_TRAILING)
        if len(raw) > 12:
            out.append((m.start(), m.start() + len(raw), raw))
    return out


def normalize(url: str) -> str:
    text = (url or "").strip()
    if not text.lower().startswith("http"):
        text = "https://" + text
    return text


def parse_link(url: str) -> tuple[str, str]:
    """返回 (类型, 关键值)：类型为 invite（私有邀请）或 username（公开群）。"""
    text = url or ""
    m = re.search(r"(?:t|telegram)\.me/(?:joinchat/|\+)([A-Za-z0-9_\-]+)",
                  text, re.I)
    if m:
        return "invite", m.group(1)
    m = re.search(r"(?:t|telegram)\.me/([A-Za-z0-9_]{4,})", text, re.I)
    if m:
        return "username", m.group(1).lstrip("@")
    return "", ""
