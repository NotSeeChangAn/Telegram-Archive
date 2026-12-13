"""账号包导出/导入：只迁移账号登录凭证，不包含聊天记录。

包内只有：
- 账号清单（手机号、备注、分组、用户名等）；
- 每个账号的 Telethon Session 文件；
- 连接所需的 api_id / api_hash（随包加密）。

聊天、联系人、附件、消息数据库都不导出，也不导入。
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

from .paths import (backups_dir, db_path, ensure_dirs, session_path, sessions_dir,
                    settings_path)
from .settings import load_settings, save_settings

ACCOUNT_FORMAT = "tgarchive-accounts"
ACCOUNT_VERSION = 2
LEGACY_FORMAT = "tgarchive-backup"
LEGACY_VERSION = 1
KDF = {"name": "argon2id", "time_cost": 3, "memory_cost": 65536,
       "parallelism": 4, "hash_len": 32}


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


def _sha(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


def _read_accounts() -> list[dict]:
    if not db_path().exists():
        return []
    conn = sqlite3.connect(str(db_path()))
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM accounts").fetchall()]
    finally:
        conn.close()


def _session_file(account: dict) -> Path | None:
    """找到账号对应的 Telethon Session 文件。"""
    name = str(account.get("session_file") or "").strip()
    if name:
        p = Path(name)
        p = p if p.is_absolute() else sessions_dir() / p.name
        if p.suffix != ".session":
            p = p.with_suffix(".session")
        if p.exists():
            return p
    p = sessions_dir() / f"account_{int(account['id'])}.session"
    return p if p.exists() else None


def _session_bytes(path: Path) -> bytes:
    """用 SQLite 备份接口读取 Session 快照，避免连接写入时复制到半个文件。"""
    fd, name = tempfile.mkstemp(prefix="tgsess_", suffix=".session")
    os.close(fd)
    tmp = Path(name)
    try:
        src = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        dst = sqlite3.connect(str(tmp))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        return tmp.read_bytes()
    except sqlite3.Error:
        return path.read_bytes()
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def export_backup(dest: str | Path, password: str,
                  include_proxy: bool = False) -> dict:
    """导出账号包：账号清单 + Session + API 凭据，不含消息。"""
    if not password or len(password) < 6:
        raise BackupError("账号包密码至少 6 位。")
    accounts = _read_accounts()
    if not accounts:
        raise BackupError("还没有账号可导出。")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    salt = os.urandom(16)
    key = _derive(password, salt, KDF)
    aes = AESGCM(key)

    settings = load_settings(settings_path())
    payload = {
        "kind": "accounts", "app": "Telegram Archive",
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "settings": {
            "api_id": int(settings.get("api_id", 0) or 0),
            "api_hash": settings.get("api_hash", ""),
        },
        "accounts": [],
    }
    if include_proxy:
        for k in ("proxy_enabled", "proxy_type", "proxy_host", "proxy_port",
                  "proxy_username", "proxy_password"):
            payload["settings"][k] = settings.get(k, "")
    files: list[tuple[str, bytes]] = []
    sessions = 0
    for a in accounts:
        session = _session_file(a)
        entry = {
            "phone": a["phone"], "label": a.get("label", ""),
            "group_name": a.get("group_name", ""),
            "username": a.get("username", ""),
            "first_name": a.get("first_name", ""),
            "auth_state": a.get("auth_state", "logged_out"),
            "session": "",
        }
        if session is not None:
            target_name = f"sessions/account_{int(a['id'])}.session"
            files.append((target_name, _session_bytes(session)))
            entry["session"] = target_name
            entry["auth_state"] = "logged_in"
            sessions += 1
        payload["accounts"].append(entry)

    files.insert(0, ("accounts.json",
                     json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")))
    manifest = {
        "format": ACCOUNT_FORMAT, "version": ACCOUNT_VERSION,
        "created_at": payload["created_at"], "source": "Telegram Archive",
        "password_protected": True, "kdf": KDF, "salt": _b64(salt),
        "account_count": len(payload["accounts"]), "session_count": sessions,
        "entries": [],
        "notes": "只含账号登录信息，不含聊天记录、联系人或附件。",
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
            "files": len(manifest["entries"]), "sessions": sessions,
            "accounts": len(payload["accounts"]), "created_at": manifest["created_at"]}


def inspect_backup(path: str | Path) -> dict:
    path = Path(path)
    if not path.exists():
        raise BackupError("账号包文件不存在。")
    try:
        with zipfile.ZipFile(path) as zf:
            raw = zf.read("backup.json")
    except (zipfile.BadZipFile, KeyError) as e:
        raise BackupError("不是有效的账号包（缺少清单或压缩包已损坏）。") from e
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise BackupError("账号包清单无法解析。") from e
    fmt = manifest.get("format")
    if fmt not in (ACCOUNT_FORMAT, LEGACY_FORMAT):
        raise BackupError("账号包格式不匹配。")
    if fmt == ACCOUNT_FORMAT and int(manifest.get("version", 0)) > ACCOUNT_VERSION:
        raise BackupError("账号包版本比当前程序更新，请先升级程序。")
    manifest["file_size"] = path.stat().st_size
    manifest["count"] = len(manifest.get("entries") or [])
    manifest["kind"] = "accounts" if fmt == ACCOUNT_FORMAT else "legacy"
    manifest["account_count"] = int(manifest.get("account_count") or 0)
    manifest["session_count"] = int(manifest.get("session_count") or 0)
    return manifest


def _decrypt_to(manifest: dict, zip_path: Path, password: str) -> Path:
    salt = _unb64(manifest["salt"])
    key = _derive(password, salt, manifest.get("kdf", KDF))
    aes = AESGCM(key)
    staging = Path(tempfile.mkdtemp(prefix="tgarchive_restore_"))
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for entry in manifest["entries"]:
                name = entry["name"]
                if ".." in name or name.startswith("/"):
                    raise BackupError("账号包内含非法路径。")
                blob = zf.read(f"data/{name}")
                try:
                    data = aes.decrypt(_unb64(entry["nonce"]), blob,
                                       name.encode("utf-8"))
                except Exception as e:  # noqa: BLE001
                    raise BackupError("账号包密码不正确，或文件已被篡改。") from e
                if _sha(data) != entry["sha256"]:
                    raise BackupError(f"条目校验失败：{name}")
                target = staging / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        return staging
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def restore_backup(path: str | Path, password: str) -> dict:
    """导入账号登录信息；不导入聊天、联系人或附件。"""
    manifest = inspect_backup(path)
    staging = _decrypt_to(manifest, Path(path), password)
    try:
        before = _snapshot_current()
        if manifest["format"] == ACCOUNT_FORMAT:
            result = _install_accounts(staging)
        else:
            result = _install_legacy(staging)
        result["pre_backup"] = before
        return result
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _snapshot_current() -> str:
    if not _read_accounts():
        return ""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = backups_dir() / f"pre_restore_{stamp}.zip"
    try:
        return export_backup(dest, "auto-local")["path"]
    except Exception:  # noqa: BLE001
        return ""


def _install_accounts(staging: Path) -> dict:
    data = json.loads((staging / "accounts.json").read_text("utf-8"))
    incoming = data.get("accounts") or []
    settings = data.get("settings") or {}
    return _merge_accounts(incoming, staging, settings)


def _install_legacy(staging: Path) -> dict:
    """兼容旧备份：只读取账号与 Session，消息库直接丢弃。"""
    db = staging / "archive.db"
    if not db.exists():
        raise BackupError("旧备份中缺少账号数据库。")
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM accounts").fetchall()]
    finally:
        conn.close()
    incoming = []
    for r in rows:
        incoming.append({
            "phone": r.get("phone", ""), "label": r.get("label", ""),
            "group_name": r.get("group_name", ""),
            "username": r.get("username", ""),
            "first_name": r.get("first_name", ""),
            "auth_state": r.get("auth_state", "logged_out"),
            "session": f"sessions/account_{int(r['id'])}.session",
        })
    settings = {}
    try:
        raw = json.loads((staging / "settings.json").read_text("utf-8"))
        if raw.get("api_id"):
            settings["api_id"] = raw["api_id"]
    except Exception:  # noqa: BLE001
        pass
    return _merge_accounts(incoming, staging, settings)


def _merge_accounts(incoming: list[dict], staging: Path, settings: dict) -> dict:
    ensure_dirs()
    conn = sqlite3.connect(str(db_path()))
    conn.row_factory = sqlite3.Row
    added = 0
    updated = 0
    restored_sessions = 0
    try:
        for entry in incoming:
            phone = str(entry.get("phone") or "").strip()
            if not phone:
                continue
            row = conn.execute("SELECT * FROM accounts WHERE phone=?", (phone,)).fetchone()
            if row is None:
                cur = conn.execute(
                    "INSERT INTO accounts(phone,label,group_name) VALUES(?,?,?)",
                    (phone, entry.get("label", ""), entry.get("group_name", "")))
                account_id = int(cur.lastrowid)
                added += 1
            else:
                account_id = int(row["id"])
                updated += 1
            session_entry = str(entry.get("session") or "")
            target = session_path(account_id).with_suffix(".session")
            if session_entry:
                src = staging / session_entry
                if src.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, target)
                    restored_sessions += 1
                    auth_state = "logged_in"
                else:
                    auth_state = entry.get("auth_state", "logged_out")
            else:
                auth_state = entry.get("auth_state", "logged_out")
            conn.execute(
                """UPDATE accounts SET label=?,group_name=?,username=?,first_name=?,
                   auth_state=?,status='offline',last_error='',updated_at=datetime('now','localtime')
                   WHERE id=?""",
                (entry.get("label", ""), entry.get("group_name", ""),
                 entry.get("username", ""), entry.get("first_name", ""),
                 auth_state, account_id))
        conn.commit()
    finally:
        conn.close()

    if settings.get("api_id") or settings.get("api_hash"):
        current = load_settings(settings_path())
        if settings.get("api_id"):
            current["api_id"] = int(settings["api_id"])
        if settings.get("api_hash"):
            current["api_hash"] = str(settings["api_hash"])
        for k in ("proxy_enabled", "proxy_type", "proxy_host", "proxy_port",
                  "proxy_username", "proxy_password"):
            if k in settings:
                current[k] = settings[k]
        save_settings(current, settings_path())
    return {"accounts": added + updated, "added": added, "updated": updated,
            "sessions": restored_sessions, "db_backup": str(db_path().with_suffix(".db.bak"))}


def auto_backup(settings: dict) -> str:
    days = int(settings.get("backup_days", 7) or 0)
    if days <= 0 or not _read_accounts():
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
    info = export_backup(dest, "auto-local", include_proxy=False)
    keep = int(settings.get("backup_keep", 5) or 5)
    for old in backups[keep:]:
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
