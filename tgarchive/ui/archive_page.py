"""消息存档：按账号浏览本地已存消息，查看上下文，手动回复。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSplitter,
    QVBoxLayout, QWidget,
)

from ..telegram.worker import friendly_error
from . import theme
from .widgets import PEER_TEXT, human_size, short_time


class ArchivePage(QWidget):
    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        self.account_filter = None
        self.chat = None
        self.messages: list[dict] = []
        self._search_mode = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        head = QHBoxLayout()
        title = QLabel("消息存档")
        title.setStyleSheet(theme.TITLE_QSS)
        head.addWidget(title)
        head.addStretch(1)
        self.hint = QLabel("消息只保存在本机数据库，不会自动发送")
        self.hint.setStyleSheet(theme.MUTED_QSS)
        head.addWidget(self.hint)
        root.addLayout(head)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("账号"))
        self.cb_account = QComboBox()
        self.cb_account.setMinimumWidth(190)
        bar.addWidget(self.cb_account)
        bar.addWidget(QLabel("类型"))
        self.cb_type = QComboBox()
        self.cb_type.addItem("全部", "")
        self.cb_type.addItem("私聊", "user")
        self.cb_type.addItem("群组", "group")
        self.cb_type.addItem("频道", "channel")
        bar.addWidget(self.cb_type)
        self.search = QLineEdit()
        self.search.setPlaceholderText("筛选会话；按回车可搜索全部已存消息…")
        self.search.setClearButtonEnabled(True)
        bar.addWidget(self.search, 1)
        self.btn_sync = QPushButton("同步会话")
        self.btn_sync.setProperty("variant", "primary")
        self.btn_hist = QPushButton("拉取历史")
        self.btn_more = QPushButton("加载更早")
        self.btn_read = QPushButton("标记已读")
        for b in (self.btn_sync, self.btn_hist, self.btn_more, self.btn_read):
            bar.addWidget(b)
        root.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        self.lbl_chats = QLabel("会话")
        self.lbl_chats.setStyleSheet(theme.CARD_TITLE_QSS)
        lv.addWidget(self.lbl_chats)
        self.chat_list = QListWidget()
        self.chat_list.setWordWrap(True)
        lv.addWidget(self.chat_list, 1)
        split.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(6)
        self.lbl_title = QLabel("选择一个会话查看消息")
        self.lbl_title.setStyleSheet(theme.CARD_TITLE_QSS)
        rv.addWidget(self.lbl_title)
        self.msg_view = QListWidget()
        self.msg_view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.msg_view.setWordWrap(True)
        self.msg_view.setSpacing(8)
        rv.addWidget(self.msg_view, 1)

        box = QHBoxLayout()
        self.composer = QPlainTextEdit()
        self.composer.setPlaceholderText(
            "输入回复内容。发送按 Telegram 普通用户权限投递，仅单条人工发送。")
        self.composer.setMaximumHeight(92)
        self.btn_send = QPushButton("发送")
        self.btn_send.setProperty("variant", "primary")
        self.btn_send.setMinimumHeight(40)
        box.addWidget(self.composer, 1)
        box.addWidget(self.btn_send)
        rv.addLayout(box)
        split.addWidget(right)
        split.setSizes([330, 720])
        root.addWidget(split, 1)

        self.cb_account.currentIndexChanged.connect(self._account_changed)
        self.cb_type.currentIndexChanged.connect(self.reload_chats)
        self.search.textChanged.connect(self.reload_chats)
        self.search.returnPressed.connect(self.search_messages)
        self.chat_list.currentItemChanged.connect(self._chat_changed)
        self.btn_sync.clicked.connect(self.sync_chats)
        self.btn_hist.clicked.connect(lambda: self.fetch_history(False))
        self.btn_more.clicked.connect(lambda: self.fetch_history(True))
        self.btn_read.clicked.connect(self.mark_read)
        self.btn_send.clicked.connect(self.send)
        self.msg_view.itemDoubleClicked.connect(self._download_media)
        QShortcut(QKeySequence("Ctrl+Return"), self.composer, activated=self.send)
        QShortcut(QKeySequence("Ctrl+Enter"), self.composer, activated=self.send)
        self.reload_accounts()

    # ---------------- 账号与会话 ----------------
    def reload_accounts(self):
        previous = self.account_filter
        self.cb_account.blockSignals(True)
        self.cb_account.clear()
        self.cb_account.addItem("全部账号", None)
        for a in self.backend.store.list_accounts():
            name = a["label"] or a["first_name"] or a["phone"]
            self.cb_account.addItem(f"{name}（{a['username'] or a['phone']}）", a["id"])
        idx = 0
        for i in range(self.cb_account.count()):
            if self.cb_account.itemData(i) == previous:
                idx = i
                break
        self.cb_account.setCurrentIndex(idx)
        self.account_filter = self.cb_account.currentData()
        self.cb_account.blockSignals(False)
        self.reload_chats()

    def _account_changed(self):
        self.account_filter = self.cb_account.currentData()
        self.reload_chats()

    def reload_chats(self):
        keyword = self.search.text().strip()
        ptype = self.cb_type.currentData() or None
        if self.account_filter is None:
            chats: list[dict] = []
            for a in self.backend.store.list_accounts():
                chats.extend(self.backend.store.list_chats(a["id"], ptype, keyword))
            chats.sort(key=lambda c: c["last_msg_at"] or "", reverse=True)
        else:
            chats = self.backend.store.list_chats(self.account_filter, ptype, keyword)
        self.chats = chats
        keep = (self.chat or {}).get("id")
        self.chat_list.blockSignals(True)
        self.chat_list.clear()
        for c in chats:
            text = f"{c['title'] or '（无标题）'}  ·  {PEER_TEXT.get(c['peer_type'], c['peer_type'])}"
            if c["unread"]:
                text += f"  ·  {c['unread']} 未读"
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, c)
            if self.account_filter is None:
                acc = self.backend.store.get_account(c["account_id"])
                if acc:
                    item.setToolTip(f"账号：{acc['label'] or acc['phone']}")
            self.chat_list.addItem(item)
        self.chat_list.blockSignals(False)
        if not chats:
            self.chat = None
            self.msg_view.clear()
            self.lbl_title.setText("暂无本地会话，选择账号后点“同步会话”。")
            return
        row = 0
        for i, c in enumerate(chats):
            if c["id"] == keep:
                row = i
                break
        self.chat_list.setCurrentRow(row)

    def _chat_changed(self, current, _previous=None):
        if current is None:
            return
        self._search_mode = False
        self.chat = current.data(Qt.UserRole)
        self.lbl_title.setText(
            f"{self.chat['title'] or '（无标题）'}  ·  "
            f"{PEER_TEXT.get(self.chat['peer_type'], self.chat['peer_type'])}")
        self.reload_messages()

    # ---------------- 消息 ----------------
    def search_messages(self):
        keyword = self.search.text().strip()
        if not keyword:
            self.reload_chats()
            return
        rows = self.backend.store.search_messages(
            keyword, account_id=self.account_filter, limit=150)
        self._search_mode = True
        self.lbl_title.setText(f"消息搜索：“{keyword}” · {len(rows)} 条结果（双击打开会话）")
        self.msg_view.clear()
        self.search_results = rows
        for m in rows:
            chat = self.backend.store.get_chat(m["chat_id"])
            title = chat["title"] if chat else "会话"
            sender = m["sender_name"] or ("我" if m["is_out"] else "未知")
            item = QListWidgetItem(
                f"{title}  ·  {sender}  ·  {short_time(m['msg_date'])}\n{m['text'] or '[附件]'}")
            item.setData(Qt.UserRole, m)
            self.msg_view.addItem(item)
        self.hint.setText(f"在本地存档中找到 {len(rows)} 条包含“{keyword}”的消息")

    def _open_search_result(self, m: dict):
        for i in range(self.chat_list.count()):
            chat = self.chat_list.item(i).data(Qt.UserRole)
            if chat["id"] == m["chat_id"]:
                self.chat_list.setCurrentRow(i)
                self.reload_messages()
                return
        QMessageBox.information(self, "提示", "这个会话不在当前筛选列表中，请切换到对应账号。")

    def reload_messages(self):
        if not self.chat:
            self.msg_view.clear()
            return
        self.messages = self.backend.store.list_messages(self.chat["id"], limit=40)
        self.messages.reverse()
        account = self.backend.store.get_account(self.chat["account_id"])
        unread = self.backend.store.unread_total(self.chat["account_id"])
        label = (account["label"] if account else "") or ""
        self.hint.setText(f"{label} 账号未读合计 {unread} 条")
        self._render()

    def _render(self):
        self.msg_view.clear()
        for m in self.messages:
            sender = m["sender_name"] or ""
            if m["is_out"]:
                sender = "我"
            when = short_time(m["msg_date"])
            head = f"{sender or '未知'}    {when}"
            body = m["text"] or ""
            if m["media_type"]:
                extra = f"[{m['media_type']}]"
                if m["media_name"]:
                    extra += f" {m['media_name']}"
                if m["media_size"]:
                    extra += f" ({human_size(m['media_size'])})"
                body = (body + "\n" if body else "") + extra
            item = QListWidgetItem(f"{head}\n{body}")
            item.setData(Qt.UserRole, m)
            if m["is_out"]:
                item.setForeground(theme.color("MUTED"))
            if m["media_type"]:
                item.setToolTip("双击下载附件")
            self.msg_view.addItem(item)
        self.msg_view.scrollToBottom()

    # ---------------- 操作 ----------------
    def sync_chats(self):
        if self.account_filter is None:
            QMessageBox.information(self, "提示", "同步会话需要先选择一个具体账号。")
            return
        self.btn_sync.setEnabled(False)
        self.hint.setText("正在同步会话列表…")
        self.backend.run_bg(lambda: self.backend.manager.sync(self.account_filter),
                            self._sync_done)

    def _sync_done(self, result, error):
        self.btn_sync.setEnabled(True)
        if error is not None:
            msg = friendly_error(error)
            self.hint.setText(f"同步失败：{msg}")
            QMessageBox.warning(self, "同步失败", msg)
            return
        self.hint.setText(f"已同步 {result} 个会话")
        self.reload_chats()

    def fetch_history(self, more: bool):
        if not self.chat:
            QMessageBox.information(self, "提示", "请先选择一个会话。")
            return
        before = self.messages[0]["msg_id"] if (more and self.messages) else None
        limit = 50 if more else 30
        self.hint.setText("正在从 Telegram 拉取历史消息…")
        self.backend.run_bg(
            lambda: self.backend.manager.fetch_history(
                self.chat["account_id"], self.chat["peer_id"], limit, before),
            self._hist_done)

    def _hist_done(self, result, error):
        if error is not None:
            self.hint.setText(f"拉取失败：{friendly_error(error)}")
            return
        self.reload_messages()
        self.hint.setText(f"已拉取 {result or 0} 条")

    def mark_read(self):
        if not self.chat:
            return
        self.backend.store.set_chat_unread(self.chat["id"], 0)
        self.backend.run_bg(lambda: self.backend.manager.mark_read(
            self.chat["account_id"], self.chat["peer_id"]))
        self._render()
        self.backend.event.emit("unread_changed", {"account_id": self.chat["account_id"]})

    def send(self):
        text = self.composer.toPlainText().strip()
        if not text:
            return
        if not self.chat:
            QMessageBox.information(self, "提示", "请先选择要发送的会话。")
            return
        if self.chat["peer_type"] == "channel":
            QMessageBox.information(self, "提示", "频道通常不允许普通账号发言。")
            return
        self.btn_send.setEnabled(False)
        self.hint.setText("正在发送…")
        self.backend.run_bg(
            lambda: self.backend.manager.send(self.chat["account_id"],
                                              self.chat["peer_id"], text),
            self._send_done)

    def _send_done(self, result, error):
        self.btn_send.setEnabled(True)
        if error is not None:
            msg = friendly_error(error)
            self.hint.setText(f"发送失败：{msg}")
            QMessageBox.warning(self, "发送失败", msg)
            return
        self.composer.clear()
        self.hint.setText("已发送")
        self.reload_messages()

    def _download_media(self, item):
        m = item.data(Qt.UserRole)
        if not m:
            return
        if self._search_mode:
            self._open_search_result(m)
            return
        if not m.get("media_type"):
            return
        self.hint.setText("正在下载附件…")
        self.backend.run_bg(
            lambda: self.backend.manager.download(m["account_id"], m["peer_id"],
                                                  m["msg_id"]),
            self._media_done)

    def _media_done(self, path, error):
        if error is not None:
            self.hint.setText(f"下载失败：{friendly_error(error)}")
            return
        self.hint.setText(f"附件已保存：{path}")
        QMessageBox.information(self, "附件", f"已保存到：\n{path}")

    # ---------------- 事件 ----------------
    def on_event(self, event_type: str, payload: dict):
        if event_type == "new_message":
            QTimer.singleShot(0, self.reload_chats)
        elif event_type == "accounts_changed":
            QTimer.singleShot(0, self.reload_accounts)
        elif event_type == "message_sent":
            if self.chat and payload.get("account_id") == self.chat["account_id"]:
                QTimer.singleShot(0, self.reload_messages)
