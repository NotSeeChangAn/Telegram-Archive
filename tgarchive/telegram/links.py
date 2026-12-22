"""Telegram 链接识别与解析：t.me/xxx、t.me/+hash、t.me/joinchat/hash、@用户名。

只识别 Telegram 自己的链接，避免把普通网址当成群邀请处理。
链接允许带查询串（如 ?start=...）、片段和频道内的消息序号。
"""
from __future__ import annotations

import re

# 链接主体：只吃 URL 里允许的 ASCII 字符，遇到中文、空格、括号即停止，
# 这样 ?start=xxx 之类的参数不会被截断，句尾标点另行裁掉。
LINK_RE = re.compile(
    r"(?<![A-Za-z0-9_.\-/])(?:https?://)?(?:t|telegram)\.me/[A-Za-z0-9_\-+/?#=&%.~]*",
    re.I)

# @用户名：前面不能紧跟英文单词字符或邮箱符号（中文算边界），长度 4–32 位。
MENTION_RE = re.compile(r"(?<![A-Za-z0-9_@/.:-])@([A-Za-z][A-Za-z0-9_]{3,31})(?![A-Za-z0-9_@])")

_TRAILING = ".,;:!?)]}，。；：！？、）】》”’"

_INVITE_RE = re.compile(r"^(?:joinchat/|\+)([A-Za-z0-9_\-]{4,})")
_USERNAME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]{3,31})(?![A-Za-z0-9_])")
_TG_SCHEME_RE = re.compile(r"tg://(resolve|join)\?(.+)$", re.I)


def _trim(raw: str) -> str:
    """裁掉句尾标点，并保证末尾不是半个路径段。"""
    return raw.rstrip(_TRAILING).rstrip(".,;:!?)]}，。；：！？、）】》”’")


def find_links(text: str) -> list[tuple[int, int, str, str]]:
    """返回 [(起, 止, 原文, 目标链接)]，已去掉句尾标点。"""
    items: list[tuple[int, int, str, str]] = []
    body = text or ""
    for m in LINK_RE.finditer(body):
        raw = _trim(m.group(0))
        if not parse_link(raw)[0]:
            continue
        items.append((m.start(), m.start() + len(raw), raw, normalize(raw)))
    for m in MENTION_RE.finditer(body):
        items.append((m.start(), m.end(), m.group(0),
                      "https://t.me/" + m.group(1)))
    items.sort(key=lambda item: item[0])
    return items


def normalize(url: str) -> str:
    text = (url or "").strip()
    low = text.lower()
    if low.startswith("tg://"):
        return text
    if not low.startswith("http"):
        text = "https://" + text
    return text


def parse_link(url: str) -> tuple[str, str]:
    """返回 (类型, 关键值)：invite=私有邀请，username=公开群/频道/用户。"""
    text = (url or "").strip()
    if not text:
        return "", ""

    m = _TG_SCHEME_RE.match(text)
    if m:
        from urllib.parse import parse_qs
        query = parse_qs(m.group(2).split("#")[0])
        if m.group(1).lower() == "join":
            invite = (query.get("invite") or [""])[0]
            if len(invite) >= 4:
                return "invite", invite
            return "", ""
        domain = (query.get("domain") or [""])[0].lstrip("@")
        if _USERNAME_RE.match(domain):
            return "username", domain
        return "", ""

    # 去掉查询串、片段和结尾斜杠，只看路径主体
    path = re.split(r"[?#]", text, maxsplit=1)[0].rstrip("/")
    m = re.search(r"(?:t|telegram)\.me/(.+)$", path, re.I)
    if not m:
        return "", ""
    rest = m.group(1)

    inv = _INVITE_RE.match(rest)
    if inv:
        return "invite", inv.group(1)

    # t.me/username、t.me/username/123（频道内消息）
    head = rest.split("/")[0]
    user = _USERNAME_RE.match(head)
    if user:
        return "username", user.group(1).lstrip("@")
    return "", ""
