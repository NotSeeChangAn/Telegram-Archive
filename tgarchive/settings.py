"""设置读写：api_hash/代理密码用当前 Windows 账户的 DPAPI 加密。"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

from .paths import settings_path

DEFAULTS = {
    "api_id": 0,
    "api_hash": "",
    "proxy_enabled": False,
    "proxy_type": "socks5",
    "proxy_host": "127.0.0.1",
    "proxy_port": 10808,
    "proxy_username": "",
    "proxy_password": "",
    "theme": "light",
    "close_to_tray": True,
    "autostart": False,
    "start_minimized": False,
    "auto_restore": True,
    "sync_dialog_limit": 100,     # 每个账号连接后同步的会话数
    "sync_message_limit": 20,     # 每个会话首次同步保留的消息条数
    "backup_days": 7,
    "backup_keep": 5,
    "update_owner": "NotSeeChangAn",
    "update_repo": "Telegram-Archive",
    "update_token": "",
    "update_proxy": "",
}


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    import ctypes
    import ctypes.wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", ctypes.wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    src = Blob(len(data), buf)
    out = Blob()
    fn = (ctypes.windll.crypt32.CryptProtectData if encrypt
          else ctypes.windll.crypt32.CryptUnprotectData)
    if not fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("DPAPI 调用失败")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def encode_secret(text: str) -> str:
    if not text:
        return ""
    raw = text.encode("utf-8")
    if sys.platform == "win32":
        try:
            return "dpapi:" + base64.b64encode(_dpapi(raw, True)).decode("ascii")
        except Exception:  # noqa: BLE001
            pass
    return "b64:" + base64.b64encode(raw).decode("ascii")


def decode_secret(text: str) -> str:
    if not text:
        return ""
    if text.startswith("dpapi:"):
        return _dpapi(base64.b64decode(text[6:]), False).decode("utf-8")
    if text.startswith("b64:"):
        return base64.b64decode(text[4:]).decode("utf-8")
    return text


def load_settings(path: Path | None = None) -> dict:
    p = Path(path) if path else settings_path()
    cfg = dict(DEFAULTS)
    if p.exists():
        try:
            raw = json.loads(p.read_text("utf-8"))
            for k in DEFAULTS:
                if k in raw:
                    cfg[k] = raw[k]
            cfg["api_hash"] = (decode_secret(raw["api_hash_enc"])
                               if raw.get("api_hash_enc")
                               else str(raw.get("api_hash", "")))
            cfg["proxy_password"] = (decode_secret(raw["proxy_password_enc"])
                                     if raw.get("proxy_password_enc")
                                     else str(raw.get("proxy_password", "")))
            cfg["update_token"] = (decode_secret(raw["update_token_enc"])
                                   if raw.get("update_token_enc")
                                   else str(raw.get("update_token", "")))
        except Exception:  # noqa: BLE001
            pass
    return cfg


def save_settings(cfg: dict, path: Path | None = None) -> None:
    p = Path(path) if path else settings_path()
    raw = {k: cfg.get(k, DEFAULTS[k]) for k in DEFAULTS
           if k not in ("api_hash", "proxy_password", "update_token")}
    raw["api_hash_enc"] = encode_secret(cfg.get("api_hash", ""))
    raw["proxy_password_enc"] = encode_secret(cfg.get("proxy_password", ""))
    raw["update_token_enc"] = encode_secret(cfg.get("update_token", ""))
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(raw, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(p)


def proxy_of(cfg: dict) -> dict | None:
    if not cfg.get("proxy_enabled") or not cfg.get("proxy_host"):
        return None
    proxy = {"proxy_type": cfg.get("proxy_type", "socks5"),
             "addr": cfg.get("proxy_host"),
             "port": int(cfg.get("proxy_port", 10808)),
             "rdns": True}
    if cfg.get("proxy_username"):
        proxy["username"] = cfg["proxy_username"]
        proxy["password"] = cfg.get("proxy_password", "")
    return proxy
