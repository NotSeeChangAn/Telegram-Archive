"""发布到 GitHub Releases：创建 tag/release 并上传资产。

令牌从 %APPDATA%\\TelegramHub\\github_token.bin 读取（DPAPI 加密），不写进源码。
用法：
  python tools/publish_release.py --repo NotSeeChangAn/Telegram-Archive \
      --tag v1.0.0 --notes-file release_notes.md \
      --asset release/TelegramArchive_EXE_v1.0.0.zip \
      --asset release/TelegramArchive_Source_v1.0.0.zip
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def read_token() -> str:
    path = Path(os.environ["APPDATA"]) / "TelegramHub" / "github_token.bin"
    raw = path.read_bytes()

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def blob(data: bytes) -> DATA_BLOB:
        buf = ctypes.create_string_buffer(data)
        return DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))

    out = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(blob(raw)), None, None, None, None, 0, ctypes.byref(out)):
        raise RuntimeError("无法解密 GitHub 令牌")
    return ctypes.string_at(out.pbData, out.cbData).decode("utf-8")


def proxy() -> str:
    try:
        with socket.create_connection(("127.0.0.1", 10808), timeout=1):
            return "http://127.0.0.1:10808"
    except OSError:
        return ""


def api(method: str, path: str, token: str, data: bytes | None = None,
        ctype: str = "application/json"):
    req = urllib.request.Request(f"https://api.github.com{path}", data=data,
                                 method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "TelegramArchive-Release")
    if data is not None:
        req.add_header("Content-Type", ctype)
    handlers = []
    p = proxy()
    if p:
        handlers.append(urllib.request.ProxyHandler({"http": p, "https": p}))
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=180) as resp:
            body = resp.read()
            return json.loads(body.decode("utf-8")) if body else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")
        raise RuntimeError(f"HTTP {e.code} {method} {path}: {detail}") from e


def upload(asset: Path, upload_url: str, token: str):
    base = upload_url.split("{")[0]
    url = f"{base}?name={urllib.parse.quote(asset.name)}"
    data = asset.read_bytes()
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", "application/zip")
    req.add_header("Content-Length", str(len(data)))
    req.add_header("User-Agent", "TelegramArchive-Release")
    handlers = []
    p = proxy()
    if p:
        handlers.append(urllib.request.ProxyHandler({"http": p, "https": p}))
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=900) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 422:  # 已存在同名资产，先删除再传
            detail = e.read().decode("utf-8", "ignore")
            raise RuntimeError(f"资产已存在，请先删除：{detail}") from e
        raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--name", default="")
    ap.add_argument("--notes-file", default="")
    ap.add_argument("--asset", action="append", default=[])
    ap.add_argument("--draft", action="store_true")
    args = ap.parse_args()
    token = read_token()
    notes = Path(args.notes_file).read_text("utf-8") if args.notes_file else ""
    name = args.name or args.tag.lstrip("v")
    try:
        release = api("GET", f"/repos/{args.repo}/releases/tags/{args.tag}", token)
        print("release 已存在:", release.get("html_url"))
    except RuntimeError:
        payload = json.dumps({"tag_name": args.tag, "name": name, "body": notes,
                              "draft": args.draft, "prerelease": False}).encode()
        release = api("POST", f"/repos/{args.repo}/releases", token, payload)
        print("创建 release:", release.get("html_url"))
    for item in args.asset:
        p = Path(item)
        print("上传", p.name, p.stat().st_size)
        info = upload(p, release["upload_url"], token)
        print("  ->", info.get("browser_download_url"))
    print("完成")


if __name__ == "__main__":
    import urllib.parse
    main()
