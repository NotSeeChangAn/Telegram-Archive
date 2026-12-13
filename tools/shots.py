"""生成界面截图用于自检（离屏渲染）。"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication

from tgarchive.bridge import Backend
from tgarchive.paths import set_data_dir
from tgarchive.ui.main_window import MainWindow

tmp = Path(tempfile.mkdtemp(prefix="tgarchive_shot_"))
set_data_dir(tmp)
app = QApplication(sys.argv)
backend = Backend()
s = backend.store
a1 = s.add_account("+8613800000001", "工作号")
s.update_account(a1, username="work_acc", first_name="工作号", auth_state="logged_in",
                 status="online", last_connect_at="2026-12-13 20:58:01")
a2 = s.add_account("+8613800000002", "生活号")
s.update_account(a2, username="life_acc", auth_state="logged_in", status="offline",
                 last_disconnect_at="2026-12-13 21:02:11", last_error="网络连接失败")
a3 = s.add_account("+8613800000003", "频道观察")
s.update_account(a3, auth_state="logged_out", status="auth_required")
c1 = s.upsert_chat(a1, 1001, "user", "小明", "ming", 2,
                   "2026-12-13 21:05:00", "文件收到了，谢谢", "小明")
c2 = s.upsert_chat(a1, 1002, "group", "产品讨论组", "", 0,
                   "2026-12-13 20:40:00", "下午的会议改到三点", "李四")
c3 = s.upsert_chat(a3, 1003, "channel", "科技快讯", "technews", 5,
                   "2026-12-13 19:22:00", "今日要闻汇总", "")
for i, (cid, pid, msg, text, out) in enumerate([
        (c1, 1001, 1, "在吗？", 0), (c1, 1001, 2, "文件收到了，谢谢", 0),
        (c1, 1001, 3, "不客气，有需要再联系。", 1),
        (c2, 1002, 4, "下午的会议改到三点", 0)], start=1):
    s.add_message(a1 if cid != c3 else a3, cid, pid, i, 700 + i,
                  "小明" if cid == c1 else ("李四" if cid == c2 else "科技快讯"),
                  text, out, "", "", 0, f"2026-12-13 21:0{i}:00")
s.set_chat_unread(c1, 2)
s.add_event(a1, "online", "已连接 Telegram")
s.add_event(a2, "offline", "网络中断，正在重连")
s.add_event(a3, "auth_required", "登录状态已失效")

window = MainWindow(backend)
window.resize(1320, 850)
window.show()
app.processEvents()
out = Path(__file__).resolve().parents[1] / "shots"
out.mkdir(exist_ok=True)
for idx, name in enumerate(("dashboard", "accounts", "archive", "monitor",
                            "backup", "settings", "about")):
    window.stack.setCurrentIndex(idx)
    window.nav.setCurrentRow(idx)
    app.processEvents()
    pix = window.grab()
    pix.save(str(out / f"{name}.png"))
    print(out / f"{name}.png", pix.size())
window.quit_app()
app.processEvents()
