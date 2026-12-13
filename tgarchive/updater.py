"""GitHub Releases 远程更新：检查、下载、校验、独立进程安装与回滚。"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from . import __version__
from .paths import app_dir, data_dir

API = "https://api.github.com"

DEFAULT_REPO = {"owner": "NotSeeChangAn", "repo": "Telegram-Archive"}


class UpdateError(Exception):
    pass


def _repo(settings: dict) -> tuple[str, str]:
    owner = (settings.get("update_owner") or DEFAULT_REPO["owner"]).strip()
    repo = (settings.get("update_repo") or DEFAULT_REPO["repo"]).strip()
    return owner, repo


def _req(url: str, token: str = "", proxy: str | None = None) -> bytes:
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"TelegramArchive/{__version__}",
        "X-GitHub-Api-Version": "2022-11-28"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=25) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("仓库或 Release 不存在（404）。") from e
        if e.code in (401, 403):
            raise UpdateError("GitHub 拒绝访问（401/403）：可能是速率限制，"
                              "或私有仓库需要在设置里配置只读令牌。") from e
        raise UpdateError(f"GitHub 接口错误：HTTP {e.code}") from e
    except urllib.error.URLError as e:
        raise UpdateError(f"无法连接 GitHub：{e.reason}") from e


def version_tuple(text: str) -> tuple:
    clean = str(text or "").strip().lstrip("vV")
    parts = []
    for chunk in clean.replace("-", ".").split("."):
        try:
            parts.append(int(chunk))
        except ValueError:
            break
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts or [0])


def check_update(settings: dict) -> dict:
    owner, repo = _repo(settings)
    token = settings.get("update_token") or ""
    proxy = settings.get("update_proxy") or ""
    raw = _req(f"{API}/repos/{owner}/{repo}/releases/latest", token, proxy)
    data = json.loads(raw.decode("utf-8"))
    latest = str(data.get("tag_name") or "").lstrip("vV")
    notes = data.get("body") or ""
    assets = []
    for a in data.get("assets") or []:
        assets.append({
            "name": a.get("name", ""),
            "size": int(a.get("size") or 0),
            "url": a.get("browser_download_url", ""),
            "digest": (a.get("digest") or "").replace("sha256:", ""),
        })
    exe = next((a for a in assets if a["name"].lower().endswith(".zip")
                and ("exe" in a["name"].lower() or "win" in a["name"].lower())), None)
    if exe is None:
        exe = next((a for a in assets if a["name"].lower().endswith(".zip")), None)
    return {
        "current": __version__, "latest": latest, "notes": notes,
        "published_at": data.get("published_at", ""),
        "html_url": data.get("html_url", ""),
        "prerelease": bool(data.get("prerelease")),
        "assets": assets, "asset": exe,
        "has_update": version_tuple(latest) > version_tuple(__version__),
    }


def download(asset: dict, settings: dict, progress=None, token: str = "") -> str:
    url = asset.get("url")
    if not url:
        raise UpdateError("这个 Release 没有可下载的 ZIP 资产。")
    target_dir = data_dir() / "updates"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / asset["name"]
    tmp = target.with_suffix(".part")
    proxy = settings.get("update_proxy") or ""
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, headers={
        "User-Agent": f"TelegramArchive/{__version__}",
        "Accept": "application/octet-stream"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with opener.open(req, timeout=60) as resp, open(tmp, "wb") as f:
            total = int(resp.headers.get("Content-Length") or asset.get("size") or 0)
            done = 0
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except urllib.error.URLError as e:
        raise UpdateError(f"下载失败：{e.reason}") from e
    tmp.replace(target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    expected = asset.get("digest") or ""
    if expected and digest != expected:
        target.unlink(missing_ok=True)
        raise UpdateError("SHA-256 校验失败，更新包可能已损坏。")
    return str(target)


def verify_zip(path: str) -> str:
    p = Path(path)
    if not p.exists():
        raise UpdateError("更新包不存在。")
    try:
        with zipfile.ZipFile(p) as zf:
            bad = zf.testzip()
            if bad is not None:
                raise UpdateError(f"更新包内部文件损坏：{bad}")
            names = zf.namelist()
    except zipfile.BadZipFile as e:
        raise UpdateError("更新包不是有效的 ZIP。") from e
    return names[0] if names else ""


def launch_helper(zip_path: str, expected_sha: str = "") -> int:
    """用当前可执行文件启动独立更新进程，主程序退出后由它替换文件。"""
    if not getattr(sys, "frozen", False):
        raise UpdateError("源码运行模式不会执行自动替换；请用打包后的 EXE 测试更新。")
    args = ["--update-apply", "--zip", zip_path, "--pid", str(os.getpid())]
    if expected_sha:
        args += ["--sha256", expected_sha]
    if getattr(sys, "frozen", False):
        exe = sys.executable
        sub = [exe, *args]
        cwd = str(app_dir())
    else:
        sub = [sys.executable, str(app_dir() / "main.py"), *args]
        cwd = str(app_dir())
    flags = 0x00000008  # DETACHED_PROCESS
    proc = subprocess.Popen(sub, cwd=cwd, creationflags=flags, close_fds=True)
    return proc.pid


def apply_update(zip_path: str, pid: int, expected_sha: str = "") -> int:
    """在独立进程中执行：等待旧进程退出 → 校验 → 备份 → 替换 → 启动 → 失败回滚。"""
    if not getattr(sys, "frozen", False):
        return 6
    log_path = data_dir() / "update.log"

    def log(msg: str):
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}\n")
        except OSError:
            pass

    log(f"更新进程启动，等待主程序 {pid} 退出")
    for _ in range(120):
        if not _alive(pid):
            break
        time.sleep(0.5)
    else:
        log("主程序未在 60 秒内退出，放弃更新")
        return 2
    p = Path(zip_path)
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    if expected_sha and digest != expected_sha:
        log("SHA-256 不匹配，拒绝安装")
        return 3
    staging = Path(tempfile.mkdtemp(prefix="tgarchive_update_"))
    backup = None
    exe = None
    try:
        with zipfile.ZipFile(p) as zf:
            zf.extractall(staging)
        roots = list(staging.iterdir())
        build = roots[0] if len(roots) == 1 and roots[0].is_dir() else staging
        exe = _find_exe(build)
        if exe is None:
            log("更新包内没有可执行文件")
            return 4
        backup = data_dir() / "backups" / f"program_{datetime.now():%Y%m%d_%H%M%S}"
        backup.mkdir(parents=True, exist_ok=True)
        log(f"备份当前程序到 {backup}")
        preserve = ("data", "backups", "data_dir.txt")
        for item in app_dir().iterdir():
            if item.name in preserve:
                continue
            target = backup / item.name
            if item.is_dir():
                shutil.copytree(item, target, dirs_exist_ok=True)
            else:
                shutil.copy2(item, target)
        # 替换：先移走再复制，避开运行中的锁定文件
        for item in list(app_dir().iterdir()):
            if item.name in preserve:
                continue
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                try:
                    item.unlink()
                except OSError:
                    pass
        for item in build.iterdir():
            target = app_dir() / item.name
            if item.is_dir():
                shutil.copytree(item, target, dirs_exist_ok=True)
            else:
                shutil.copy2(item, target)
        log("文件替换完成，启动新版本")
        marker = data_dir() / "startup_ok"
        try:
            marker.unlink(missing_ok=True)
        except OSError:
            pass
        proc = subprocess.Popen([str(app_dir() / exe.name)], cwd=str(app_dir()),
                                creationflags=0x00000008)
        for _ in range(24):
            if marker.exists():
                log("新版本已正常启动")
                return 0
            if proc.poll() is not None:
                log("新版本启动进程已退出")
                break
            time.sleep(0.5)
        log("新版本未在 12 秒内写入启动标记，执行回滚")
        try:
            proc.terminate()
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError("新版本启动验证失败")
    except Exception as e:  # noqa: BLE001
        log(f"更新失败，尝试回滚：{e}")
        try:
            if backup is not None and backup.exists():
                for item in backup.iterdir():
                    target = app_dir() / item.name
                    if item.is_dir():
                        shutil.copytree(item, target, dirs_exist_ok=True)
                    else:
                        shutil.copy2(item, target)
                if exe is not None:
                    subprocess.Popen([str(app_dir() / exe.name)], cwd=str(app_dir()),
                                     creationflags=0x00000008)
        except Exception as e2:  # noqa: BLE001
            log(f"回滚失败：{e2}")
        return 5
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        import ctypes
        from ctypes import wintypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return False
        code = wintypes.DWORD()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    except Exception:  # noqa: BLE001
        return False


def _find_exe(root: Path) -> Path | None:
    for p in root.rglob("*.exe"):
        if p.name.lower().startswith("telegram"):
            return p.relative_to(root)
    for p in root.rglob("*.exe"):
        return p.relative_to(root)
    return None
