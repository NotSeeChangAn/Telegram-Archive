"""加密备份与恢复：把数据库、Session 与配置打包成带密码的 ZIP。

格式（v1）：
- backup.json：明文清单（格式、版本、KDF 参数、盐、每个条目的 nonce 与 SHA-256）；
- 其余条目：Argon2id 派生的 AES-256-GCM 密文，AAD 为条目名。
Session 文件从不以明文落进备份包，也不上传到任何远端。
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .paths import (backups_dir, db_path, settings_path, sessions_dir,
                    data_dir, ensure_dirs)

BACKUP_FORMAT = "tgarchive-backup"
BACKUP_VERSION = 1
KDF = {"name": "argon2id", "time_cost": 3, "memory_cost": 65536,
       "parallelism": 4, "hash_len": 32}
PUBLIC_SETTINGS_KEYS = ("api_id", "theme", "close_to_tray", "autostart",
                        "start_minimized", "auto_restore", "sync_dialog_limit",
                        "sync_message_limit", "backup_days", "backup_keep")


class BackupError(Exception):
    pass


def _derive(password: str, salt: bytes, kdf: dict) -> bytes:
    return hash_secret_raw(password.encode("utf-8"), salt,
                           time_cost=int(kdf["time_cost"]),
                           memory_cost=int(kdf["memory_cost"]),
                           parallelism=int(kdf["parallelism"]),
                           hash_len=int(kdf["hash_len"]), type=Type.ID)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def _snapshot_db() -> Path:
    ensure_dirs()
    tmp = Path(tempfile.mkstemp(prefix="tgarchive_", suffix=".db")[1])
    src = sqlite3.connect(str(db_path()))
    dst = sqlite3.connect(str(tmp))
    try:
        with src:
            src.backup(dst)
    finally:
        dst.close()
        src.close()
    return tmp


def export_backup(dest: str | Path, password: str, include_proxy: bool = False) -> dict:
    if not password or len(password) < 6:
        raise BackupError("备份密码至少 6 位。")
    if not db_path().exists():
        raise BackupError("还没有数据库可导出。")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    salt = os.urandom(16)
    key = _derive(password, salt, KDF)
    aes = AESGCM(key)
    snapshot = _snapshot_db()
    files: list[tuple[str, bytes]] = []
    try:
        files.append(("archive.db", snapshot.read_bytes()))
    finally:
        try:
            snapshot.unlink(missing_ok=True)
        except OSError:
            pass

    public = {}
    if settings_path().exists():
        try:
            cfg = json.loads(settings_path().read_text("utf-8"))
        except Exception:  # noqa: BLE001
            cfg = {}
        public = {k: cfg[k] for k in PUBLIC_SETTINGS_KEYS if k in cfg}
    if include_proxy:
        for k in ("proxy_enabled", "proxy_type", "proxy_host", "proxy_port",
                  "proxy_username", "proxy_password"):
            if k in cfg:
                public[k] = cfg[k]
    files.append(("settings.json", json.dumps(public, ensure_ascii=False,
                                             indent=2).encode("utf-8")))

    for p in sorted(sessions_dir().glob("*.session")):
        if p.is_file():
            files.append((f"sessions/{p.name}", p.read_bytes()))

    manifest = {
        "format": BACKUP_FORMAT, "version": BACKUP_VERSION,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": "Telegram Archive", "password_protected": True,
        "kdf": KDF, "salt": _b64(salt), "entries": [],
        "notes": "内含加密后的 Telegram Session，请妥善保管。",
    }
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for name, data in files:
            nonce = os.urandom(12)
            blob = aes.encrypt(nonce, data, name.encode("utf-8"))
            manifest["entries"].append({"name": name, "nonce": _b64(nonce),
                                        "sha256": _sha(data), "size": len(data)})
            zf.writestr(f"data/{name}", blob)
        zf.writestr("backup.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return {"path": str(dest), "size": dest.stat().st_size,
            "files": len(manifest["entries"]),
            "sessions": len(set(e["name"] for e in manifest["entries"]
                                if e["name"].startswith("sessions/"))),
            "created_at": manifest["created_at"]}


def _sha(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


def inspect_backup(path: str | Path) -> dict:
    path = Path(path)
    if not path.exists():
        raise BackupError("备份文件不存在。")
    try:
        with zipfile.ZipFile(path) as zf:
            raw = zf.read("backup.json")
    except (zipfile.BadZipFile, KeyError) as e:
        raise BackupError("不是有效的备份包（缺少清单或压缩包已损坏）。") from e
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise BackupError("备份清单无法解析。") from e
    if manifest.get("format") != BACKUP_FORMAT:
        raise BackupError("备份格式不匹配。")
    if int(manifest.get("version", 0)) > BACKUP_VERSION:
        raise BackupError("备份版本比当前程序更新，请先升级程序。")
    manifest["file_size"] = path.stat().st_size
    manifest["count"] = len(manifest.get("entries") or [])
    return manifest


def restore_backup(path: str | Path, password: str) -> dict:
    """校验并恢复到 data 目录；调用前必须停止后台连接并关闭数据库。"""
    manifest = inspect_backup(path)
    zip_path = Path(path)
    salt = _unb64(manifest["salt"])
    key = _derive(password, salt, manifest.get("kdf", KDF))
    aes = AESGCM(key)
    staging = Path(tempfile.mkdtemp(prefix="tgarchive_restore_"))
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for entry in manifest["entries"]:
                name = entry["name"]
                if ".." in name or name.startswith("/"):
                    raise BackupError("备份内含非法路径。")
                blob = zf.read(f"data/{name}")
                try:
                    data = aes.decrypt(_unb64(entry["nonce"]), blob,
                                       name.encode("utf-8"))
                except Exception as e:  # noqa: BLE001
                    raise BackupError("备份密码不正确，或文件已被篡改。") from e
                if _sha(data) != entry["sha256"]:
                    raise BackupError(f"条目校验失败：{name}")
                target = staging / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        if not (staging / "archive.db").exists():
            raise BackupError("备份中缺少数据库文件。")
        return _install(staging)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _install(staging: Path) -> dict:
    ensure_dirs()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    pre = backups_dir() / f"pre_restore_{stamp}.zip"
    try:
        info = export_backup(pre, "pre-restore", include_proxy=True)
        safe_zip = info["path"]
    except Exception:  # noqa: BLE001
        safe_zip = ""
    if db_path().exists():
        shutil.copy2(db_path(), db_path().with_suffix(".db.bak"))
    shutil.copy2(staging / "archive.db", db_path())
    restored_sessions = 0
    sessions_dir().mkdir(parents=True, exist_ok=True)
    for p in (staging / "sessions").glob("*.session") if (staging / "sessions").exists() else []:
        shutil.copy2(p, sessions_dir() / p.name)
        restored_sessions += 1
    if (staging / "settings.json").exists():
        incoming = json.loads((staging / "settings.json").read_text("utf-8"))
        current = {}
        if settings_path().exists():
            try:
                current = json.loads(settings_path().read_text("utf-8"))
            except Exception:  # noqa: BLE001
                current = {}
        merged = dict(current)
        for k, v in incoming.items():
            if k not in ("api_id", "api_hash", "api_hash_enc"):
                merged[k] = v
        from .settings import save_settings
        save_settings(merged)
    return {"sessions": restored_sessions, "pre_backup": safe_zip,
            "db_backup": str(db_path().with_suffix(".db.bak"))}


def auto_backup(settings: dict) -> str:
    days = int(settings.get("backup_days", 7) or 0)
    if days <= 0:
        return ""
    backups = sorted(backups_dir().glob("auto_*.zip"),
                     key=lambda p: p.stat().st_mtime, reverse=True)
    if backups:
        age = (datetime.now().timestamp() - backups[0].stat().st_mtime) / 86400
        if age < days:
            return ""
    ensure_dirs()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = backups_dir() / f"auto_{stamp}.zip"
    # 自动备份不设密码：仅存在本机，用于快速回滚；手动导出才要求密码。
    info = export_backup(dest, "auto-local", include_proxy=False)
    keep = int(settings.get("backup_keep", 5) or 5)
    for old in backups[keep - 1:]:
        try:
            old.unlink()
        except OSError:
            pass
    return info["path"]


def list_local_backups() -> list[dict]:
    ensure_dirs()
    out = []
    for p in sorted(backups_dir().glob("*.zip"), key=lambda x: x.stat().st_mtime,
                    reverse=True):
        out.append({"path": str(p), "name": p.name, "size": p.stat().st_size,
                    "mtime": datetime.fromtimestamp(p.stat().st_mtime)
                    .strftime("%Y-%m-%d %H:%M")})
    return out
