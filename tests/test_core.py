"""核心逻辑测试：数据库、加密备份、版本比较、敏感配置。"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import pytest

from tgarchive import backup, updater
from tgarchive.settings import (decode_secret, encode_secret, load_settings,
                                save_settings)
from tgarchive.store import Store
from tgarchive.telegram.manager import Manager


@pytest.fixture()
def store(tmp_path):
    s = Store(tmp_path / "test.db")
    yield s
    s.close()


def test_account_and_message(store):
    aid = store.add_account("+8613800000001", "工作号")
    assert store.get_account(aid)["label"] == "工作号"
    chat_id = store.upsert_chat(aid, 42, "user", "小明", "ming", 2,
                                "2026-12-13 10:00:00", "你好", "小明")
    assert store.chat_by_peer(aid, 42)["unread"] == 2
    payload = {"account_id": aid, "peer_id": 42, "peer_type": "user",
               "title": "小明", "msg_id": 7, "sender_id": 9, "sender_name": "小明",
               "is_out": 0, "text": "新消息", "msg_date": "2026-12-13 10:05:00"}
    info = store.ingest(payload)
    assert info["is_new"] and info["unread"] == 3
    assert store.ingest(payload)["is_new"] is False
    assert store.list_messages(chat_id)[0]["text"] == "新消息"
    assert store.recent_messages()[0]["title"] == "小明"
    store.set_chat_unread(chat_id, 0)
    assert store.unread_total(aid) == 0


def test_history_does_not_bump_unread(store):
    aid = store.add_account("+8613800000002")
    store.save_history({"account_id": aid, "peer_id": 88, "peer_type": "group",
                        "title": "群", "msg_id": 3, "text": "历史",
                        "msg_date": "2026-01-01 00:00:00"})
    chat = store.chat_by_peer(aid, 88)
    assert chat["unread"] == 0
    assert store.stats()["messages"] == 1


def _patch_backup_dirs(monkeypatch, tmp_path):
    _patch_backup_root(monkeypatch, tmp_path)


def _patch_backup_root(monkeypatch, root):
    paths = {name: (lambda p=p: p) for name, p in {
        "db_path": root / "archive.db",
        "settings_path": root / "settings.json",
        "sessions_dir": root / "sessions",
        "backups_dir": root / "backups",
        "media_dir": root / "media",
    }.items()}
    (root / "sessions").mkdir(parents=True, exist_ok=True)
    (root / "backups").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(backup, "db_path", paths["db_path"])
    monkeypatch.setattr(backup, "settings_path", paths["settings_path"])
    monkeypatch.setattr(backup, "sessions_dir", paths["sessions_dir"])
    monkeypatch.setattr(backup, "backups_dir", paths["backups_dir"])
    monkeypatch.setattr(backup, "session_path",
                        lambda aid: root / "sessions" / f"account_{aid}")
    monkeypatch.setattr(backup, "ensure_dirs", lambda: None)


def test_backup_roundtrip_and_password(monkeypatch, tmp_path, store):
    _patch_backup_dirs(monkeypatch, tmp_path)
    store.add_account("+8613800000001", "工作号")
    store._conn.close()
    src = sqlite3.connect(str(tmp_path / "archive.db"))
    s2 = sqlite3.connect(str(store.path))
    s2.backup(src)
    s2.close()
    src.close()
    (tmp_path / "sessions" / "account_1.session").write_bytes(b"fake-session")
    (tmp_path / "settings.json").write_text(json.dumps({"api_id": 123,
                                                        "theme": "dark"}), "utf-8")

    zpath = tmp_path / "out" / "b.zip"
    info = backup.export_backup(zpath, "password123", include_proxy=False)
    assert info["sessions"] == 1
    assert info["accounts"] == 1
    data = zpath.read_bytes()
    assert b"fake-session" not in data  # Session 不以明文进入压缩包
    import zipfile
    with zipfile.ZipFile(zpath) as zf:
        names = zf.namelist()
    assert "data/accounts.json" in names
    assert not any("archive.db" in n or "messages" in n for n in names)
    manifest = backup.inspect_backup(zpath)
    assert manifest["version"] == 2
    assert manifest["account_count"] == 1

    result = backup.restore_backup(zpath, "password123")
    assert result["sessions"] == 1
    assert (tmp_path / "sessions" / "account_1.session").read_bytes() == b"fake-session"
    with pytest.raises(backup.BackupError):
        backup.restore_backup(zpath, "badpass")


def test_account_package_migrates_without_chat_tables(monkeypatch, tmp_path):
    pc1 = tmp_path / "pc1"
    pc2 = tmp_path / "pc2"
    _patch_backup_root(monkeypatch, pc1)
    s1 = Store(pc1 / "archive.db")
    aid = s1.add_account("+8613800000123", "迁移号")
    s1.close()
    (pc1 / "sessions" / f"account_{aid}.session").write_bytes(b"portable-session")
    (pc1 / "settings.json").write_text(
        json.dumps({"api_id": 777, "api_hash": "a" * 32}), "utf-8")
    pkg = pc1 / "out" / "migrate.zip"
    backup.export_backup(pkg, "migrate123")

    _patch_backup_root(monkeypatch, pc2)
    s2 = Store(pc2 / "archive.db")
    s2.close()
    result = backup.restore_backup(pkg, "migrate123")
    assert result["added"] == 1 and result["sessions"] == 1
    assert (pc2 / "sessions" / "account_1.session").read_bytes() == b"portable-session"
    conn = sqlite3.connect(str(pc2 / "archive.db"))
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    assert "chats" not in tables and "messages" not in tables
    cfg = load_settings(pc2 / "settings.json")
    assert cfg["api_id"] == 777 and cfg["api_hash"] == "a" * 32


def test_store_drops_old_message_tables(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(str(path))
    conn.executescript("""
    CREATE TABLE chats(id INTEGER PRIMARY KEY, account_id INTEGER, title TEXT);
    CREATE TABLE messages(id INTEGER PRIMARY KEY, account_id INTEGER, text TEXT);
    INSERT INTO chats(account_id, title) VALUES(1, '旧会话');
    INSERT INTO messages(account_id, text) VALUES(1, '旧消息');
    """)
    conn.commit()
    conn.close()
    s = Store(path)
    s.close()
    conn = sqlite3.connect(str(path))
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    assert "chats" not in tables and "messages" not in tables


def test_corrupt_backup_rejected(monkeypatch, tmp_path):
    _patch_backup_dirs(monkeypatch, tmp_path)
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    with pytest.raises(backup.BackupError):
        backup.inspect_backup(bad)


def test_group_field(store):
    aid = store.add_account("+8613800000003", "分组号", "工作")
    assert store.get_account(aid)["group_name"] == "工作"
    store.update_account(aid, group_name="生活")
    assert store.get_account(aid)["group_name"] == "生活"


def test_settings_roundtrip(tmp_path):
    path = tmp_path / "settings.json"
    cfg = {"api_id": 123, "api_hash": "f" * 32, "proxy_enabled": True,
           "proxy_type": "socks5", "proxy_host": "127.0.0.1", "proxy_port": 1080,
           "proxy_username": "u", "proxy_password": "p", "theme": "dark",
           "update_owner": "o", "update_repo": "r", "update_token": "tok",
           "update_proxy": "http://127.0.0.1:8080"}
    save_settings(cfg, path)
    loaded = load_settings(path)
    assert loaded["api_hash"] == "f" * 32
    assert loaded["proxy_enabled"] is True
    assert loaded["proxy_password"] == "p"
    assert loaded["update_token"] == "tok"
    assert loaded["update_repo"] == "r"
    raw = json.loads(path.read_text("utf-8"))
    text = path.read_text("utf-8")
    assert '"update_token":' not in text and '"api_hash":' not in text
    assert raw["api_hash_enc"].startswith(("dpapi:", "b64:"))


@pytest.mark.parametrize("a,b,expected", [
    ("1.0.0", "1.0.1", True), ("v1.2.0", "1.2", False),
    ("1.10.0", "1.9.0", False), ("1.0.0", "2.0.0-beta", True),
])
def test_version_compare(a, b, expected):
    assert (updater.version_tuple(b) > updater.version_tuple(a)) is expected


def test_secret_roundtrip():
    token = "abcdef0123456789"
    encoded = encode_secret(token)
    assert token not in encoded
    assert decode_secret(encoded) == token
    assert decode_secret("") == ""


def test_app_dir_env_override(monkeypatch, tmp_path):
    from tgarchive import paths

    monkeypatch.setenv("TGARCHIVE_HOME", str(tmp_path))
    assert paths.app_dir() == tmp_path.resolve()


def test_patch_manifest_and_incompatible(tmp_path):
    import zipfile

    z = tmp_path / "patch.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Telegram_Archive.exe", b"fake")
        zf.writestr("patch.json", json.dumps({
            "type": "exe_only", "version": "1.0.5", "internal_sig": ""}))
    assert updater.patch_manifest(z)["type"] == "exe_only"

    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Telegram_Archive.exe", b"fake")
        zf.writestr("patch.json", json.dumps({
            "type": "exe_only", "version": "1.0.5", "internal_sig": "deadbeef"}))
    with pytest.raises(updater.UpdateError):
        updater.patch_manifest(z)


def test_download_falls_back_from_pages(monkeypatch, tmp_path):
    payload = b"update-bytes"
    digest = __import__("hashlib").sha256(payload).hexdigest()
    seen = []

    def fake(url, target, settings, token, progress=None, size=0):
        seen.append(url)
        if url.startswith(updater.PAGES):
            raise updater.UpdateError("pages unavailable")
        target.write_bytes(payload)

    monkeypatch.setattr(updater, "_download_one", fake)
    monkeypatch.setattr(updater, "data_dir", lambda: tmp_path)
    asset = {"name": "x.zip", "url": "https://github.com/a/b/x.zip",
             "size": len(payload), "digest": digest}
    out = updater.download(asset, {}, status=lambda s: None)
    assert Path(out).read_bytes() == payload
    assert seen[0].startswith(updater.PAGES)
    assert any("github.com" in u for u in seen)


def test_login_watchdog_starts_on_background_loop(store):
    """登录回调在普通线程里，看门狗必须切回 asyncio 线程再创建任务。"""
    manager = Manager(store, {"api_id": 1, "api_hash": "x"}, lambda *a: None)
    manager.start()
    aid = store.add_account("+8613800000099", "测试")
    worker = manager.worker(store.get_account(aid))

    async def fake_sign_in(code, password=""):
        return {"ok": True, "username": "tester", "first_name": "测试"}

    worker.sign_in = fake_sign_in
    result = manager.submit_code(aid, "12345")
    assert result["ok"] is True
    deadline = time.time() + 1.5
    while time.time() < deadline and worker._watch_task is None:
        time.sleep(0.05)
    assert worker._watch_task is not None
    assert not worker._watch_task.get_loop().is_closed()
    manager.stop()
