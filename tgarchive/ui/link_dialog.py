"""消息里的 Telegram 群组链接：先看群资料，再决定要不要加入。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout,
                               QLabel, QMessageBox, QPushButton, QVBoxLayout)

from ..telegram.links import normalize
from ..telegram.worker import friendly_error
from . import theme
from .widgets import mask_phone

TYPE_TEXT = {"group": "群组", "channel": "频道", "user": "用户"}


class LinkPreviewDialog(QDialog):
    """点击 t.me 链接后弹出：展示群资料，并提供“加入群组”。"""

    def __init__(self, parent, backend, account: dict, url: str):
        super().__init__(parent)
        self.backend = backend
        self.account = account
        self.url = normalize(url)
        self.info: dict = {}
        self.open_peer: int | None = None
        self.joined_now = False
        self._busy = False

        self.setWindowTitle("Telegram 链接")
        self.setMinimumWidth(480)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        head = QHBoxLayout()
        self.lbl_title = QLabel("正在查询…")
        self.lbl_title.setStyleSheet(theme.TITLE_QSS)
        self.lbl_title.setWordWrap(True)
        head.addWidget(self.lbl_title, 1)
        root.addLayout(head)

        self.lbl_meta = QLabel("")
        self.lbl_meta.setWordWrap(True)
        theme.muted(self.lbl_meta)
        root.addWidget(self.lbl_meta)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(6)
        self.lbl_about = QLabel("")
        self.lbl_about.setWordWrap(True)
        cl.addWidget(self.lbl_about)
        self.lbl_link = QLabel(self.url)
        self.lbl_link.setWordWrap(True)
        self.lbl_link.setTextInteractionFlags(Qt.TextSelectableByMouse)
        theme.muted(self.lbl_link)
        cl.addWidget(self.lbl_link)
        root.addWidget(card)

        self.lbl_status = QLabel("正在向 Telegram 查询这个链接…")
        self.lbl_status.setWordWrap(True)
        theme.muted(self.lbl_status)
        root.addWidget(self.lbl_status)

        account_name = (account.get("label") or account.get("first_name")
                        or mask_phone(account.get("phone", "")))
        self.lbl_account = QLabel(f"使用账号：{account_name}")
        theme.muted(self.lbl_account)
        root.addWidget(self.lbl_account)

        row = QHBoxLayout()
        self.btn_join = QPushButton("加入群组")
        self.btn_join.setProperty("variant", "primary")
        self.btn_open = QPushButton("打开会话")
        self.btn_copy = QPushButton("复制链接")
        self.btn_close = QPushButton("关闭")
        self.btn_join.setEnabled(False)
        self.btn_open.setEnabled(False)
        for b in (self.btn_join, self.btn_open, self.btn_copy, self.btn_close):
            b.setMinimumHeight(34)
        row.addWidget(self.btn_join)
        row.addWidget(self.btn_open)
        row.addStretch(1)
        row.addWidget(self.btn_copy)
        row.addWidget(self.btn_close)
        root.addLayout(row)

        self.btn_join.clicked.connect(self._join)
        self.btn_open.clicked.connect(self._open)
        self.btn_copy.clicked.connect(
            lambda: QApplication.clipboard().setText(self.url))
        self.btn_close.clicked.connect(self.reject)

        self.backend.run_bg(
            lambda: self.backend.manager.preview_link(self.account["id"], self.url),
            self._preview_done)

    # ---------------- 预览 ----------------
    def _preview_done(self, result, error):
        if error is not None:
            self.lbl_title.setText("无法读取这个链接")
            self.lbl_status.setText(friendly_error(error))
            return
        self.info = result or {}
        if self.info.get("expired"):
            self.lbl_title.setText("链接已失效")
            self.lbl_status.setText("邀请链接已过期或被撤销，请让对方重新生成一个。")
            return
        if self.info.get("blocked"):
            self.lbl_title.setText("无法查看这个链接")
            self.lbl_status.setText(self.info["blocked"])
            return
        title = self.info.get("title") or "（无名称）"
        self.lbl_title.setText(title)
        is_user = bool(self.info.get("is_user"))
        kind = TYPE_TEXT.get(self.info.get("peer_type"), "群组")
        bits = [kind]
        members = int(self.info.get("members") or 0)
        if members:
            bits.append(f"{members:,} 位成员")
        if self.info.get("username"):
            bits.append("@" + self.info["username"])
        if self.info.get("is_bot"):
            bits.append("机器人")
        if self.info.get("verified"):
            bits.append("官方认证")
        if self.info.get("scam"):
            bits.append("被标记为可疑")
        self.lbl_meta.setText(" · ".join(bits))
        about = (self.info.get("about") or "").strip()
        if about:
            self.lbl_about.setText(about[:400])
        else:
            self.lbl_about.setText(
                "这个用户没有公开简介。" if is_user else "这个群没有公开简介。")

        if is_user:
            self.btn_join.hide()
            self.open_peer = int(self.info.get("peer_id") or 0) or None
            self.btn_open.setEnabled(bool(self.open_peer))
            self.lbl_status.setText(
                "这是用户账号，点“打开会话”即可查看历史并直接发消息。")
            return

        if self.info.get("kicked"):
            self.btn_join.setEnabled(False)
            self.lbl_status.setText("这个账号被该群封禁，无法加入。")
            return
        if self.info.get("joined"):
            self.open_peer = int(self.info.get("peer_id") or 0) or None
            self.btn_open.setEnabled(bool(self.open_peer))
            self.lbl_status.setText("这个账号已经在群里，可以直接打开会话。")
            return
        if self.info.get("need_request"):
            self.lbl_status.setText("这个群需要管理员审批，点“加入群组”会提交申请。")
        else:
            self.lbl_status.setText("确认无误后点“加入群组”，会以当前账号真实加入。")
        self.btn_join.setEnabled(True)

    # ---------------- 加入 ----------------
    def _join(self):
        if self._busy:
            return
        title = self.info.get("title") or "这个群"
        name = (self.account.get("label") or self.account.get("first_name")
                or mask_phone(self.account.get("phone", "")))
        ask = (f"用账号「{name}」加入「{title}」？\n\n"
               "加入后你的账号会出现在群成员列表里，并可能收到群消息。")
        if QMessageBox.question(self, "确认加入", ask) != QMessageBox.Yes:
            return
        self._busy = True
        self.btn_join.setEnabled(False)
        self.btn_join.setText("正在加入…")
        self.lbl_status.setText("正在向 Telegram 提交加入请求…")
        self.backend.run_bg(
            lambda: self.backend.manager.join_link(self.account["id"], self.url),
            self._join_done)

    def _join_done(self, result, error):
        self._busy = False
        self.btn_join.setText("加入群组")
        if error is not None:
            msg = friendly_error(error)
            self.lbl_status.setText(f"加入失败：{msg}")
            QMessageBox.warning(self, "加入失败", msg)
            self.btn_join.setEnabled(True)
            return
        result = result or {}
        if result.get("pending"):
            self.lbl_status.setText("已提交加入申请，等待管理员审批。")
            QMessageBox.information(self, "已提交申请",
                                    "这个群需要管理员审批，申请已送出，通过后会出现在会话列表。")
            return
        self.joined_now = True
        self.info.update(result)
        title = result.get("title") or self.info.get("title") or "群组"
        self.open_peer = int(result.get("peer_id") or 0) or None
        self.lbl_status.setText(f"已加入「{title}」。")
        self.btn_open.setEnabled(bool(self.open_peer))
        self.lbl_meta.setText(
            f"{TYPE_TEXT.get(result.get('peer_type'), '群组')} · 已加入")
        self.backend.event.emit("chats_synced", {"account_id": self.account["id"]})
        QMessageBox.information(self, "已加入",
                                f"已加入「{title}」，可以点“打开会话”查看消息。")

    def _open(self):
        if not self.open_peer:
            return
        if self.info.get("peer_type") == "user":
            try:
                self.backend.manager.save_peer(
                    self.account["id"], self.open_peer, "user",
                    self.info.get("title") or "",
                    self.info.get("username") or "")
            except Exception:  # noqa: BLE001
                pass
        self.accept()
