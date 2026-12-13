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
PAGES = "https://notseechangan.github.io/Telegram-Archive"
MANIFEST_URL = f"{PAGES}/updates/latest.json"
MIRROR_PREFIXES = ("https://ghproxy.net/", "https://ghfast.top/")

DEFAULT_REPO = {"owner": "NotSeeChangAn", "repo": "Telegram-Archive"}


class UpdateError(Exception):
    pass


def _repo(settings: dict) -> tuple[str, str]:
    owner = (settings.get("update_owner") or DEFAULT_REPO["owner"]).strip()
    repo = (settings.get("update_repo") or DEFAULT_REPO["repo"]).strip()
    return owner, repo


def internal_signature(root: Path | None = None) -> str:
    """运行库目录的轻量指纹：文件名 + 大小，用于判断只换 EXE 是否安全。"""
    if root is None:
        root = app_dir() / "_internal"
    if not root.exists():
        return ""
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            h.update(rel.encode("utf-8"))
            h.update(b"\0")
            h.update(str(p.stat().st_size).encode())
            h.update(b"\n")
    return h.hexdigest()[:16]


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


def _check_manifest(settings: dict) -> dict:
    """Pages 上的静态更新清单，作为无法访问 GitHub API 时的备用源。"""
    raw = _req(MANIFEST_URL, "", settings.get("update_proxy") or "")
    data = json.loads(raw.decode("utf-8"))
    latest = str(data.get("version") or data.get("tag_name") or "").lstrip("vV")
    assets = []
    for a in data.get("assets") or []:
        assets.append({
            "name": a.get("name", ""),
            "size": int(a.get("size") or 0),
            "url": a.get("url", ""),
            "digest": (a.get("digest") or "").replace("sha256:", ""),
        })
    patch = next((a for a in assets if a["name"].lower().endswith(".zip")
                  and "patch" in a["name"].lower()), None)
    full = next((a for a in assets if a["name"].lower().endswith(".zip")
                 and ("exe" in a["name"].lower() or "win" in a["name"].lower())), None)
    if full is None:
        full = next((a for a in assets if a["name"].lower().endswith(".zip")), None)
    return {
        "current": __version__, "latest": latest, "notes": data.get("notes", ""),
        "published_at": data.get("published_at", ""),
        "html_url": data.get("html_url", ""),
        "prerelease": False, "assets": assets, "asset": full, "patch": patch,
        "has_update": version_tuple(latest) > version_tuple(__version__),
    }


def check_update(settings: dict) -> dict:
    owner, repo = _repo(settings)
    token = settings.get("update_token") or ""
    proxy = settings.get("update_proxy") or ""
    # 默认公开仓库优先读 Pages 静态清单：国内不挂代理也能秒开，
    # 不必先等 GitHub API 超时。
    if (owner, repo) == (DEFAULT_REPO["owner"], DEFAULT_REPO["repo"]) and not token:
        try:
            return _check_manifest(settings)
        except Exception:  # noqa: BLE001
            pass
    try:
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
        patch = next((a for a in assets if a["name"].lower().endswith(".zip")
                      and "patch" in a["name"].lower()), None)
        exe = next(
            (a for a in assets if a["name"].lower().endswith(".zip")
             and ("exe" in a["name"].lower() or "win" in a["name"].lower())),
            None)
        if exe is None:
            exe = next((a for a in assets if a["name"].lower().endswith(".zip")
                        and "patch" not in a["name"].lower()), None)
        return {
            "current": __version__, "latest": latest, "notes": notes,
            "published_at": data.get("published_at", ""),
            "html_url": data.get("html_url", ""),
            "prerelease": bool(data.get("prerelease")),
            "assets": assets, "asset": exe, "patch": patch,
            "has_update": version_tuple(latest) > version_tuple(__version__),
        }
    except UpdateError as exc:
        # GitHub API 被墙或触发限流时，走 Pages 上的静态清单。
        if (owner, repo) == (DEFAULT_REPO["owner"], DEFAULT_REPO["repo"]):
            return _check_manifest(settings)
        raise exc


def _download_one(url: str, target: Path, settings: dict, token: str,
                  progress=None, size: int = 0) -> None:
    if size >= 1024 * 1024:
        try:
            _download_segments(url, target, settings, token, progress, size)
            return
        except UpdateError as e:
            if str(e) != "RANGE_UNSUPPORTED":
                raise
    proxy = settings.get("update_proxy") or ""
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, headers={
        "User-Agent": f"TelegramArchive/{__version__}",
        "Accept": "application/octet-stream"})
    if token and url.startswith("https://github.com/"):
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with opener.open(req, timeout=20) as resp, open(target, "wb") as f:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise UpdateError(f"{e}") from e


def _download_segments(url: str, target: Path, settings: dict, token: str,
                       progress, size: int) -> None:
    """四线程分段下载；单连接被限速时能明显缩短无 VPN 更新耗时。"""
    import threading

    parts = 4
    seg = (size + parts - 1) // parts
    proxy = settings.get("update_proxy") or ""
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    done = 0
    lock = threading.Lock()
    errors: list[Exception] = []

    def worker(i: int):
        nonlocal done
        start = i * seg
        end = min(size - 1, start + seg - 1)
        part = target.with_name(f"{target.name}.seg{i}")
        req = urllib.request.Request(url, headers={
            "User-Agent": f"TelegramArchive/{__version__}",
            "Range": f"bytes={start}-{end}",
            "Accept": "application/octet-stream"})
        if token and url.startswith("https://github.com/"):
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with opener.open(req, timeout=20) as resp:
                if resp.status != 206:
                    raise UpdateError("RANGE_UNSUPPORTED")
                got = 0
                with open(part, "wb") as f:
                    while True:
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)
                        got += len(chunk)
                        with lock:
                            done += len(chunk)
                            if progress:
                                progress(done, size)
                if got != end - start + 1:
                    raise UpdateError(f"分段 {i} 长度不完整")
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,), daemon=True)
               for i in range(parts)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        for p in target.parent.glob(f"{target.name}.seg*"):
            p.unlink(missing_ok=True)
        raise errors[0]
    try:
        with open(target, "wb") as out:
            for i in range(parts):
                part = target.with_name(f"{target.name}.seg{i}")
                with open(part, "rb") as f:
                    out.write(f.read())
                part.unlink()
    except OSError as e:
        raise UpdateError(f"合并下载分段失败：{e}") from e


def download(asset: dict, settings: dict, progress=None, token: str = "",
             status=None) -> str:
    """按“Pages 镜像 → GitHub 直连 → 公共镜像”顺序尝试，适配无 VPN 环境。"""
    url = asset.get("url")
    name = asset.get("name") or "update.zip"
    if not name.lower().endswith(".zip"):
        raise UpdateError("更新资产不是 ZIP 文件。")
    target_dir = data_dir() / "updates"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / name
    tmp = target.with_suffix(".part")

    candidates: list[tuple[str, str]] = []
    custom = (settings.get("update_mirror") or "").strip()
    if custom:
        candidates.append(("自定义镜像", custom.rstrip("/") + "/" + (url or "")))
    candidates.append(("更新镜像", f"{PAGES}/updates/{name}"))
    if url:
        candidates.append(("GitHub 直连", url))
    if url:
        for prefix in MIRROR_PREFIXES:
            candidates.append(("公共镜像", prefix + url))
    seen_urls = set()
    ordered: list[tuple[str, str]] = []
    for label, u in candidates:
        if u and u not in seen_urls:
            seen_urls.add(u)
            ordered.append((label, u))
    errors = []
    for label, u in ordered:
        if status:
            status(f"正在通过{label}下载更新包…")
        try:
            tmp.unlink(missing_ok=True)
            _download_one(u, tmp, settings, token, progress,
                          int(asset.get("size") or 0))
            digest = hashlib.sha256(tmp.read_bytes()).hexdigest()
            expected = (asset.get("digest") or "").lower()
            if expected and digest != expected:
                tmp.unlink(missing_ok=True)
                raise UpdateError("SHA-256 校验失败，更新包可能已损坏")
            tmp.replace(target)
            return str(target)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{label}：{e}")
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
    detail = "；".join(errors[-3:])
    raise UpdateError("更新包下载失败，已尝试所有线路。"
                      f"{(' ' + detail) if detail else ''}")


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


def patch_manifest(path: str) -> dict | None:
    """若 ZIP 是只替换 EXE 的补丁，返回并校验其补丁清单。"""
    p = Path(path)
    try:
        with zipfile.ZipFile(p) as zf:
            names = zf.namelist()
            if "patch.json" not in names:
                return None
            data = json.loads(zf.read("patch.json").decode("utf-8"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None
    if data.get("type") != "exe_only":
        return None
    expected = data.get("internal_sig") or ""
    if expected and expected != internal_signature():
        raise UpdateError("当前程序运行库与补丁不匹配，需要下载完整更新包。")
    return data


def launch_helper(zip_path: str, expected_sha: str = "") -> int:
    """用当前可执行文件启动独立更新进程，主程序退出后由它替换文件。"""
    if not getattr(sys, "frozen", False):
        raise UpdateError("源码运行模式不会执行自动替换；请用打包后的 EXE 测试更新。")
    args = ["--update-apply", "--zip", zip_path, "--pid", str(os.getpid())]
    if expected_sha:
        args += ["--sha256", expected_sha]
    # Windows 会锁定正在运行的 EXE，helper 必须从临时副本启动；
    # PyInstaller 是 onedir 模式，只复制 EXE 会缺少 _internal 而无法运行。
    helper_root = Path(tempfile.gettempdir())
    for old in helper_root.glob("tgarchive_helper_*"):
        try:
            if old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
            else:
                old.unlink()
        except OSError:
            pass
    helper_dir = Path(tempfile.mkdtemp(prefix="tgarchive_helper_"))
    ignore = shutil.ignore_patterns("data", "backups", "data_dir.txt")
    shutil.copytree(app_dir(), helper_dir / "app", ignore=ignore)
    helper = helper_dir / "app" / Path(sys.executable).name
    env = dict(os.environ, TGARCHIVE_HOME=str(app_dir()))
    proc = subprocess.Popen([str(helper), *args], cwd=str(app_dir()), env=env,
                            creationflags=0x00000008, close_fds=True)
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

    def restart_old():
        try:
            subprocess.Popen([sys.executable], cwd=str(app_dir()),
                             creationflags=0x00000008)
        except Exception:  # noqa: BLE001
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
    if not p.exists():
        log("更新包不存在")
        restart_old()
        return 3
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    if expected_sha and digest != expected_sha:
        log("SHA-256 不匹配，拒绝安装")
        restart_old()
        return 3
    staging = Path(tempfile.mkdtemp(prefix="tgarchive_update_"))
    backup = None
    exe = None
    try:
        with zipfile.ZipFile(p) as zf:
            zf.extractall(staging)
        roots = list(staging.iterdir())
        build = roots[0] if len(roots) == 1 and roots[0].is_dir() else staging
        manifest = None
        mp = staging / "patch.json"
        if not mp.exists():
            mp = build / "patch.json"
        if mp.exists():
            try:
                manifest = json.loads(mp.read_text("utf-8"))
            except (OSError, ValueError):
                manifest = None
        if manifest and manifest.get("type") == "exe_only":
            sig = manifest.get("internal_sig") or ""
            if sig and sig != internal_signature():
                log("运行库指纹与补丁不匹配，拒绝只替换 EXE")
                restart_old()
                return 7
            exe = _find_exe(build)
            if exe is None:
                log("补丁包内没有可执行文件")
                restart_old()
                return 4
        else:
            exe = _find_exe(build)
            if exe is None:
                log("更新包内没有可执行文件")
                restart_old()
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
        is_patch = bool(manifest and manifest.get("type") == "exe_only")
        if is_patch:
            log("只替换补丁列出的程序文件")
            for item in build.iterdir():
                if item.name == "patch.json":
                    continue
                target = app_dir() / item.name
                if item.is_dir():
                    shutil.copytree(item, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, target)
        else:
            # 完整包：先移走再复制，避开运行中的锁定文件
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
                if item.name == "patch.json":
                    continue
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
                    subprocess.Popen([sys.executable], cwd=str(app_dir()),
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
