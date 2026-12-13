"""路径：程序目录与用户数据目录分离，支持自定义数据目录。"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def app_dir() -> Path:
    # 更新 helper 从临时副本运行，需要通过环境变量指回真实程序目录。
    override = os.environ.get("TGARCHIVE_HOME")
    if override:
        return Path(override).resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _pointer() -> Path:
    return app_dir() / "data_dir.txt"


def custom_data_dir() -> Path | None:
    p = _pointer()
    if not p.exists():
        return None
    try:
        text = p.read_text("utf-8").strip()
    except Exception:  # noqa: BLE001
        return None
    if not text:
        return None
    try:
        target = Path(text).expanduser()
        target.mkdir(parents=True, exist_ok=True)
        return target
    except OSError:
        return None


def set_custom_data_dir(path: str | Path | None) -> None:
    p = _pointer()
    if not path:
        p.unlink(missing_ok=True)
        return
    target = Path(path).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    p.write_text(str(target), "utf-8")


def set_data_dir(path: str | Path):
    """运行时切换数据目录（测试与迁移用）。"""
    set_custom_data_dir(path)


def ensure_dirs() -> None:
    d = data_dir()
    for sub in ("sessions", "backups", "media"):
        (d / sub).mkdir(parents=True, exist_ok=True)


def data_dir() -> Path:
    d = custom_data_dir() or (app_dir() / "data")
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path() -> Path:
    return data_dir() / "archive.db"


def sessions_dir() -> Path:
    d = data_dir() / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def session_path(account_id: int) -> Path:
    return sessions_dir() / f"account_{account_id}"


def backups_dir() -> Path:
    d = data_dir() / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def media_dir() -> Path:
    d = data_dir() / "media"
    d.mkdir(parents=True, exist_ok=True)
    return d


def settings_path() -> Path:
    return data_dir() / "settings.json"
