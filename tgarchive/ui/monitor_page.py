"""连接监控：每个账号的实时连接状态、健康检查与连接事件。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QLabel, QListWidget, QPushButton,
    QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import theme
from .widgets import LEVEL_TEXT, STATUS_TEXT, mask_phone, short_time


class MonitorPage(QWidget):
    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        head = QHBoxLayout()
        title = QLabel("连接监控")
        title.setStyleSheet(theme.TITLE_QSS)
        head.addWidget(title)
        head.addStretch(1)
        self.health = QLabel("")
        self.health.setStyleSheet(theme.MUTED_QSS)
        head.addWidget(self.health)
        root.addLayout(head)

        bar = QHBoxLayout()
        self.btn_check = QPushButton("立即检查")
        self.btn_check.setProperty("variant", "primary")
        self.btn_restore = QPushButton("恢复所有已知账号")
        self.btn_logs = QPushButton("刷新")
        bar.addWidget(self.btn_check)
        bar.addWidget(self.btn_restore)
        bar.addWidget(self.btn_logs)
        bar.addStretch(1)
        root.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(10)

        left = QFrame()
        left.setObjectName("card")
        lv = QVBoxLayout(left)
        lv.setContentsMargins(16, 14, 16, 14)
        lv.setSpacing(10)
        t = QLabel("账号状态")
        t.setStyleSheet(theme.CARD_TITLE_QSS)
        lv.addWidget(t)
        self.table = QTableWidget(0, 7)
        self.table.setObjectName("innerTable")
        self.table.setHorizontalHeaderLabels([
            "账号", "手机号", "登录", "连接", "最近连接", "最近断开", "异常原因"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        lv.addWidget(self.table, 1)
        split.addWidget(left)

        right = QFrame()
        right.setObjectName("card")
        rv = QVBoxLayout(right)
        rv.setContentsMargins(16, 14, 16, 14)
        rv.setSpacing(10)
        t2 = QLabel("连接事件")
        t2.setStyleSheet(theme.CARD_TITLE_QSS)
        rv.addWidget(t2)
        self.events = QListWidget()
        self.events.setObjectName("plainList")
        self.events.setWordWrap(True)
        rv.addWidget(self.events, 1)
        split.addWidget(right)
        split.setSizes([620, 420])
        root.addWidget(split, 1)

        self.btn_check.clicked.connect(self.refresh)
        self.btn_logs.clicked.connect(self.load_events)
        self.btn_restore.clicked.connect(self.restore_all)

        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()
        self.load_events()

    def refresh(self):
        accounts = self.backend.store.list_accounts()
        self.table.setRowCount(len(accounts))
        online = 0
        for r, a in enumerate(accounts):
            if a["status"] == "online":
                online += 1
            vals = [a["label"] or a["first_name"] or "—", mask_phone(a["phone"]),
                    "已登录" if a["auth_state"] == "logged_in" else "未登录",
                    STATUS_TEXT.get(a["status"], a["status"]),
                    short_time(a["last_connect_at"]), short_time(a["last_disconnect_at"]),
                    a["last_error"] or ""]
            for c, text in enumerate(vals):
                item = QTableWidgetItem(str(text))
                if c == 3:
                    if a["status"] == "online":
                        item.setForeground(theme.color("SUCCESS"))
                    elif a["status"] in ("offline", "auth_required", "stopped"):
                        item.setForeground(theme.color("DANGER"))
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        try:
            health = self.backend.manager.health()
            loop = health.get("loop") or health.get("loop_running")
            loaded = health.get("handles", health.get("loaded", 0))
            self.health.setText(
                f"后台线程 {'运行中' if loop else '已停止'} · "
                f"在线 {online}/{len(accounts)} · 已加载 {loaded} 个客户端")
        except Exception:  # noqa: BLE001
            self.health.setText(f"在线 {online}/{len(accounts)}")

    def load_events(self):
        self.events.clear()
        for e in self.backend.store.list_events(200):
            prefix = f"#{e['account_id']}  " if e["account_id"] else ""
            line = f"{short_time(e['ts'])}  {prefix}{e['detail'] or e['state']}"
            self.events.addItem(line)

    def restore_all(self):
        self.health.setText("正在按错峰顺序恢复账号连接…")
        self.backend.run_bg(lambda: self.backend.manager.restore_connections(),
                            lambda r, e: self.health.setText(
                                "恢复流程已发起" if e is None else f"恢复失败：{e}"))
