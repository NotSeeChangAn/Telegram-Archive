"""界面通用文案与小工具。"""
from __future__ import annotations

from datetime import datetime

STATUS_TEXT = {
    "online": "正常连接",
    "connecting": "正在连接",
    "reconnecting": "正在重连",
    "offline": "已断开",
    "stopped": "已停止",
    "auth_required": "登录失效",
}
AUTH_TEXT = {
    "logged_in": "已登录",
    "logged_out": "未登录",
    "awaiting_code": "等待验证码",
    "awaiting_password": "等待两步密码",
    "awaiting_qr": "等待扫码",
}
PEER_TEXT = {"user": "私聊", "group": "群组", "channel": "频道"}
LEVEL_TEXT = {"info": "信息", "warning": "警告", "error": "错误"}


def mask_phone(phone: str) -> str:
    text = str(phone or "")
    if len(text) <= 4:
        return text
    if text.startswith("+"):
        return text[:4] + "*" * max(0, len(text) - 8) + text[-4:]
    return text[:3] + "*" * max(0, len(text) - 7) + text[-4:]


def short_time(text: str) -> str:
    if not text:
        return ""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.strptime(str(text)[:19], fmt)
            return dt.strftime("%m-%d %H:%M")
        except ValueError:
            continue
    return str(text)[:16]


def human_size(size) -> str:
    try:
        n = float(size or 0)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return ""
