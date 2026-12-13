"""仪表盘：账号概览、本次消息缓存与最近消息。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QPushButton,
    QVBoxLayout, QWidget,
)

from . import theme
from .widgets import STATUS_TEXT, mask_phone, short_time


class StatCard(QFrame):
    def __init__(self, title: str):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        t = QLabel(title)
        t.setStyleSheet(theme.MUTED_QSS)
        lay.addWidget(t)
        self.value = QLabel("0")
        self.value.setStyleSheet(f"font-size:24px;font-weight:700;color:{theme.P['TEXT']};")
        lay.addWidget(self.value)
        self.sub = QLabel("")
        self.sub.setStyleSheet(theme.MUTED_QSS)
        lay.addWidget(self.sub)

    def set(self, value, sub: str = ""):
        self.value.setText(str(value))
        self.sub.setText(sub)


class DashboardPage(QWidget):
    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        head = QHBoxLayout()
        title = QLabel("仪表盘")
        title.setStyleSheet(theme.TITLE_QSS)
        head.addWidget(title)
        head.addStretch(1)
        self.btn_start = QPushButton("恢复全部账号")
        self.btn_start.setProperty("variant", "primary")
        head.addWidget(self.btn_start)
        root.addLayout(head)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.card_accounts = StatCard("账号总数")
        self.card_online = StatCard("当前在线")
        self.card_unread = StatCard("未读消息")
        self.card_archive = StatCard("本次消息缓存")
        for i, c in enumerate((self.card_accounts, self.card_online,
                               self.card_unread, self.card_archive)):
            grid.addWidget(c, 0, i)
        root.addLayout(grid)

        row = QHBoxLayout()
        left = QFrame()
        left.setObjectName("card")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(16, 14, 16, 14)
        t = QLabel("账号状态")
        t.setStyleSheet(theme.CARD_TITLE_QSS)
        ll.addWidget(t)
        self.account_list = QListWidget()
        self.account_list.setObjectName("plainList")
        self.account_list.setFrameShape(QFrame.NoFrame)
        ll.addWidget(self.account_list, 1)
        row.addWidget(left, 1)

        right = QFrame()
        right.setObjectName("card")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(16, 14, 16, 14)
        t2 = QLabel("最近收到的消息")
        t2.setStyleSheet(theme.CARD_TITLE_QSS)
        rl.addWidget(t2)
        self.recent = QListWidget()
        self.recent.setObjectName("plainList")
        self.recent.setFrameShape(QFrame.NoFrame)
        self.recent.setWordWrap(True)
        rl.addWidget(self.recent, 1)
        row.addWidget(right, 1)
        root.addLayout(row, 1)

        note = QLabel("本工具只保存账号登录信息：消息仅本次运行内查看，退出即清空；"
                      "不会自动发送、群发或执行任何定时投放。")
        note.setStyleSheet(theme.MUTED_QSS)
        root.addWidget(note)

        self.btn_start.clicked.connect(self.restore_all)
        self.timer = QTimer(self)
        self.timer.setInterval(10000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def restore_all(self):
        self.backend.run_bg(lambda: self.backend.manager.restore_connections(),
                            lambda r, e: None)

    def refresh(self):
        accounts = self.backend.store.list_accounts()
        stats = self.backend.store.stats()
        online = sum(1 for a in accounts if a["status"] == "online")
        self.card_accounts.set(len(accounts),
                              f"已登录 {sum(1 for a in accounts if a['auth_state'] == 'logged_in')}")
        self.card_online.set(online, f"已停止 {sum(1 for a in accounts if a['status'] == 'stopped')}")
        self.card_unread.set(stats.get("unread", 0), "全部账号合计")
        self.card_archive.set(stats.get("messages", 0),
                             f"{stats.get('chats', 0)} 个会话")

        self.account_list.clear()
        for a in accounts:
            name = a["label"] or a["first_name"] or mask_phone(a["phone"])
            status = STATUS_TEXT.get(a["status"], a["status"])
            extra = ""
            if a["status"] != "online" and a["last_error"]:
                extra = f" · {a['last_error'][:28]}"
            self.account_list.addItem(f"{name}  ·  {mask_phone(a['phone'])}  ·  {status}{extra}")
        if not accounts:
            self.account_list.addItem("还没有账号，先在“账号管理”添加并登录。")

        self.recent.clear()
        for m in self.backend.store.recent_messages(12):
            sender = m["sender_name"] or ""
            if m["is_out"]:
                sender = "我"
            self.recent.addItem(f"{short_time(m['msg_date'])}  {m['title'] or '会话'}\n"
                                f"{sender}：{(m['text'] or '[附件]')[:80]}")

    def on_event(self, event_type: str, payload: dict):
        if event_type in ("new_message", "account_state", "message_sent",
                          "accounts_changed"):
            QTimer.singleShot(0, self.refresh)
