"""无界面冒烟测试：数据层、备份加密、界面可实例化。"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication

from tgarchive import backup, __version__
from tgarchive.bridge import Backend
from tgarchive.paths import set_data_dir
from tgarchive.ui.main_window import MainWindow


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="tgarchive_smoke_"))
    set_data_dir(tmp)
    app = QApplication(sys.argv)
    backend = Backend()
    store = backend.store

    aid = store.add_account("+8613800000001", "测试号")
    print("account", aid)
    store.update_account(aid, auth_state="logged_in", status="online",
                         username="smoke_user")
    chat_id = store.upsert_chat(aid, 123456, "user", "测试联系人", "smoke_user",
                                3, "2026-12-13 10:00:00", "你好", "小明")
    ok = store.add_message(aid, chat_id, 123456, 1, 999, "小明", "你好", 0,
                           "photo", "pic.jpg", 1024, "2026-12-13 10:00:00")
    store.ingest({"account_id": aid, "peer_id": 123456, "peer_type": "user",
                  "title": "测试联系人", "msg_id": 2, "sender_id": 999,
                  "sender_name": "小明", "is_out": 0, "text": "在吗",
                  "media_type": "", "media_name": "", "media_size": 0,
                  "msg_date": "2026-12-13 10:01:00"})
    store.set_chat_unread(chat_id, 3)
    print("chat", chat_id, "msg", ok, "unread", store.unread_total(aid))
    assert store.list_messages(chat_id, limit=10)
    assert store.recent_messages(5)
    assert store.stats()["messages"] == 2

    cfg = {"api_id": 12345, "api_hash": "a" * 32, "theme": "dark",
           "sync_dialog_limit": 100, "backup_days": 7}
    import json
    from tgarchive.settings import save_settings
    save_settings(cfg)

    zpath = tmp / "backup_test.zip"
    info = backup.export_backup(zpath, "testpass123")
    print("backup", info)
    manifest = backup.inspect_backup(zpath)
    print("manifest", manifest["count"], manifest["version"])
    backend.manager.stop()
    store.close()
    result = backup.restore_backup(zpath, "testpass123")
    print("restore", result)
    try:
        backup.restore_backup(zpath, "wrongpass")
        print("ERROR: wrong password accepted")
        return 1
    except backup.BackupError as e:
        print("wrong password rejected:", e)

    # 重新构建 backend 验证恢复结果
    backend2 = Backend()
    assert backend2.store.list_accounts(), "恢复后账号丢失"
    assert backend2.store.stats()["messages"] == 2, "恢复后消息丢失"
    print("restored accounts", len(backend2.store.list_accounts()))

    window = MainWindow(backend2)
    window.show()
    app.processEvents()
    print("pages", window.stack.count(), "title", window.windowTitle(),
          "version", __version__)
    window.quit_app()
    app.processEvents()
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
