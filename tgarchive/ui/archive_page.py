"""消息查看：气泡式消息、会话列表与手动回复。"""
from __future__ import annotations

import html

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QKeySequence, QPainter,
                           QPainterPath, QPen, QShortcut, QTextDocument)
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
    QSplitter, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget,
)

from ..telegram.links import find_links, normalize
from ..telegram.worker import friendly_error
from . import theme
from .link_dialog import LinkPreviewDialog
from .widgets import PEER_TEXT, human_size, short_time


class ChatList(QListWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setSpacing(0)
        self.setObjectName("chatList")
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for i in range(self.count()):
            self.item(i).setSizeHint(QSize(self.viewport().width(), 74))
        self.doItemsLayout()


class MessageList(QListWidget):
    linkClicked = Signal(str, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.NoFrame)
        self.setSpacing(0)
        self.setObjectName("messageList")
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMouseTracking(True)

    def resizeEvent(self, event):
        bar = self.verticalScrollBar()
        at_bottom = bar.maximum() - bar.value() < 8
        super().resizeEvent(event)
        self.doItemsLayout()
        if at_bottom:
            self.scrollToBottom()

    def _link_at(self, pos):
        index = self.indexAt(pos)
        if not index.isValid():
            return ""
        delegate = self.itemDelegate()
        if not hasattr(delegate, "link_at"):
            return ""
        return delegate.link_at(index, pos)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            url = self._link_at(event.position().toPoint())
            if url:
                index = self.indexAt(event.position().toPoint())
                self.linkClicked.emit(url, index.data(Qt.UserRole) or {})
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        url = self._link_at(event.position().toPoint())
        self.viewport().setCursor(
            Qt.PointingHandCursor if url else Qt.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseDoubleClickEvent(self, event):
        # 双击落在链接上时只当作“看群资料”，不要顺带触发下载附件。
        if event.button() == Qt.LeftButton and self._link_at(
                event.position().toPoint()):
            return
        super().mouseDoubleClickEvent(event)


def _message_text(m: dict) -> str:
    body = m.get("text") or ""
    if m.get("media_type"):
        extra = f"[{m['media_type']}]"
        if m.get("media_name"):
            extra += f" {m['media_name']}"
        if m.get("media_size"):
            extra += f" ({human_size(m['media_size'])})"
        body = (body + "\n" if body else "") + extra + "\n双击下载附件"
    return body or "（空消息）"


class BubbleDelegate(QStyledItemDelegate):
    """把每条消息画成左/右气泡，跟随浅色/深色主题；群链接可点。"""

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    # ---------------- 富文本与几何 ----------------
    @staticmethod
    def _html(text: str, color: str, link_color: str) -> str:
        out: list[str] = []
        last = 0
        for start, end, raw in find_links(text):
            out.append(html.escape(text[last:start]))
            href = normalize(raw)
            out.append(
                f'<a href="{html.escape(href, quote=True)}" '
                f'style="color:{link_color};text-decoration:underline;">'
                f"{html.escape(raw)}</a>")
            last = end
        out.append(html.escape(text[last:]))
        body = "".join(out).replace("\n", "<br>")
        return f'<span style="color:{color};">{body}</span>'

    def _doc(self, m: dict, font: QFont, width: float, outgoing: bool):
        p = theme.P
        color = p["BUBBLE_OUT_TEXT"] if outgoing else p["BUBBLE_TEXT"]
        link_color = "#dbeafe" if outgoing else p["PRIMARY"]
        doc = QTextDocument()
        doc.setDocumentMargin(0)
        doc.setDefaultFont(font)
        doc.setHtml(self._html(_message_text(m), color, link_color))
        doc.setTextWidth(max(60.0, float(width)))
        return doc

    def _measure(self, m: dict, font: QFont, width: int):
        outgoing = bool(m.get("is_out"))
        max_text_w = max(180, min(560, int(max(420, width) * 0.62)))
        doc = self._doc(m, font, max_text_w, outgoing)
        text_w = min(float(max_text_w), max(150.0, float(doc.idealWidth())))
        doc = self._doc(m, font, text_w, outgoing)
        bubble_w = int(text_w) + 24
        bubble_h = max(38, int(doc.size().height()) + 20)
        return bubble_w, bubble_h, bubble_h + 40

    def _bubble_rect(self, rect: QRect, m: dict, font: QFont) -> QRect:
        bubble_w, bubble_h, _ = self._measure(m, font, rect.width())
        adjusted = rect.adjusted(8, 0, -8, 0)
        if m.get("is_out"):
            x = adjusted.right() - bubble_w
        else:
            x = adjusted.left() + 36 + 8
        return QRect(x, adjusted.top() + 26, bubble_w, bubble_h)

    def link_at(self, index, pos) -> str:
        m = index.data(Qt.UserRole) or {}
        if not m:
            return ""
        rect = self.view.visualRect(index) if self.view else QRect()
        font = self.view.font() if self.view else QFont()
        bubble = self._bubble_rect(rect, m, font)
        area_w = bubble.width() - 24
        area_h = bubble.height() - 18
        local = QPointF(pos) - QPointF(bubble.left() + 12, bubble.top() + 9)
        if not (0 <= local.x() <= area_w and 0 <= local.y() <= area_h):
            return ""
        doc = self._doc(m, font, area_w, bool(m.get("is_out")))
        return doc.documentLayout().anchorAt(local) or ""

    def sizeHint(self, option, index):
        m = index.data(Qt.UserRole) or {}
        width = self.view.viewport().width() if self.view else 760
        return QSize(width, self._measure(m, option.font, width)[2])

    def paint(self, painter, option, index):
        m = index.data(Qt.UserRole) or {}
        if not m:
            return
        p = theme.P
        outgoing = bool(m.get("is_out"))
        bubble = self._bubble_rect(option.rect, m, option.font)
        adjusted = option.rect.adjusted(8, 0, -8, 0)
        header_font = QFont(option.font)
        header_font.setPointSizeF(max(8.0, option.font.pointSizeF() - 1.5))

        head_y = adjusted.top() + 6

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        if not outgoing:
            av = QRect(adjusted.left() + 2, bubble.top() - 2, 32, 32)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(p["PRIMARY_SOFT"]))
            painter.drawEllipse(av)
            painter.setPen(QPen(QColor(p["PRIMARY"])))
            painter.setFont(header_font)
            letter = ((m.get("sender_name") or "?").strip()[:1] or "?")
            painter.drawText(av, Qt.AlignCenter, letter)

        sender = m.get("sender_name") or ("我" if outgoing else "未知")
        when = short_time(m.get("msg_date"))
        prefix = m.get("_search_title") or ""
        head = f"{prefix}  ·  {sender}  ·  {when}" if prefix else f"{sender}  ·  {when}"
        painter.setFont(header_font)
        painter.setPen(QPen(QColor(p["MUTED"])))
        if outgoing:
            painter.drawText(QRect(adjusted.left(), head_y, adjusted.width() - 4,
                                  16), Qt.AlignRight | Qt.AlignVCenter, head)
        else:
            painter.drawText(QRect(bubble.left(), head_y,
                                  adjusted.right() - bubble.left(), 16),
                             Qt.AlignLeft | Qt.AlignVCenter, head)

        path = QPainterPath()
        path.addRoundedRect(QRectF(bubble), 14, 14)
        painter.fillPath(path, QColor(p["BUBBLE_OUT"] if outgoing
                                      else p["BUBBLE_IN"]))
        if not outgoing:
            painter.setPen(QPen(QColor(p["BORDER"]), 1))
            painter.drawRoundedRect(bubble, 14, 14)

        area_w = bubble.width() - 24
        area_h = bubble.height() - 18
        doc = self._doc(m, option.font, area_w, outgoing)
        painter.translate(bubble.left() + 12, bubble.top() + 9)
        painter.setClipRect(QRectF(0, 0, area_w, area_h))
        doc.drawContents(painter, QRectF(0, 0, area_w, area_h))

        painter.restore()


class ChatDelegate(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, option, index):
        return QSize(self.view.viewport().width() if self.view else 320, 74)

    def paint(self, painter, option, index):
        c = index.data(Qt.UserRole) or {}
        if not c:
            return
        p = theme.P
        selected = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        rect = option.rect.adjusted(3, 3, -3, -3)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        if selected:
            painter.setBrush(QColor(p["PRIMARY_SOFT"]))
        elif hover:
            painter.setBrush(QColor(p["HOVER"]))
        else:
            painter.setBrush(Qt.NoBrush)
        if selected or hover:
            painter.drawRoundedRect(rect, 12, 12)

        av = QRect(rect.left() + 10, rect.top() + 17, 36, 36)
        painter.setBrush(QColor(p["PRIMARY_SOFT"]))
        painter.drawEllipse(av)
        painter.setPen(QPen(QColor(p["PRIMARY"])))
        title_font = QFont(option.font)
        title_font.setBold(True)
        title_font.setPointSizeF(option.font.pointSizeF() + 0.5)
        painter.setFont(title_font)
        letter = ((c.get("title") or "?").strip()[:1] or "?")
        painter.drawText(av, Qt.AlignCenter, letter)

        unread = int(c.get("unread") or 0)
        left = rect.left() + 56
        right = rect.right() - 12
        if unread:
            badge_font = QFont(option.font)
            badge_font.setPointSizeF(max(8.0, option.font.pointSizeF() - 0.5))
            bfm = QFontMetrics(badge_font)
            badge_w = max(22, bfm.horizontalAdvance(str(unread)) + 12)
            badge = QRect(rect.right() - 10 - badge_w, rect.top() + 15, badge_w, 20)
            painter.setBrush(QColor(p["PRIMARY"]))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(badge, 10, 10)
            painter.setPen(QPen(QColor("#ffffff")))
            painter.setFont(badge_font)
            painter.drawText(badge, Qt.AlignCenter, str(unread))
            right -= badge_w + 8

        painter.setFont(title_font)
        painter.setPen(QPen(QColor(p["TEXT"])))
        title = str(c.get("title") or "（无标题）")
        elided = QFontMetrics(title_font).elidedText(title, Qt.ElideRight,
                                                    max(40, right - left))
        painter.drawText(QRect(left, rect.top() + 13, right - left, 20),
                         Qt.AlignLeft | Qt.AlignVCenter, elided)

        sub_font = QFont(option.font)
        sub_font.setPointSizeF(max(8.0, option.font.pointSizeF() - 1.5))
        painter.setFont(sub_font)
        painter.setPen(QPen(QColor(p["MUTED"])))
        kind = PEER_TEXT.get(c.get("peer_type"), c.get("peer_type") or "")
        preview = (c.get("last_msg_text") or "暂无消息").replace("\n", " ")
        sub = f"{kind}  ·  {preview}"
        elided_sub = QFontMetrics(sub_font).elidedText(sub, Qt.ElideRight,
                                                      max(40, right - left))
        painter.drawText(QRect(left, rect.top() + 36, right - left, 18),
                         Qt.AlignLeft | Qt.AlignVCenter, elided_sub)
        painter.restore()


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
        root.setSpacing(16)

        head = QHBoxLayout()
        title = QLabel("消息查看")
        theme.title(title)
        head.addWidget(title)
        head.addStretch(1)
        self.hint = QLabel("点击消息里的群链接可查看资料并加入")
        theme.muted(self.hint)
        head.addWidget(self.hint)
        root.addLayout(head)

        toolbar = QFrame()
        toolbar.setObjectName("toolbar")
        bar = QHBoxLayout(toolbar)
        bar.setContentsMargins(12, 9, 12, 9)
        bar.setSpacing(8)
        bar.addWidget(QLabel("账号"))
        self.cb_account = QComboBox()
        self.cb_account.setMinimumWidth(170)
        bar.addWidget(self.cb_account)
        bar.addSpacing(4)
        bar.addWidget(QLabel("类型"))
        self.cb_type = QComboBox()
        self.cb_type.addItem("全部", "")
        self.cb_type.addItem("私聊", "user")
        self.cb_type.addItem("群组", "group")
        self.cb_type.addItem("频道", "channel")
        bar.addWidget(self.cb_type)
        self.search = QLineEdit()
        self.search.setPlaceholderText("筛选当前账号的会话…")
        self.search.setClearButtonEnabled(True)
        bar.addWidget(self.search, 1)
        self.btn_sync = QPushButton("同步会话")
        self.btn_sync.setProperty("variant", "primary")
        bar.addWidget(self.btn_sync)
        root.addWidget(toolbar)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(10)

        left = QFrame()
        left.setObjectName("card")
        lv = QVBoxLayout(left)
        lv.setContentsMargins(14, 14, 14, 12)
        lv.setSpacing(8)
        left_head = QHBoxLayout()
        self.lbl_chats = QLabel("会话")
        theme.card_title(self.lbl_chats)
        left_head.addWidget(self.lbl_chats)
        left_head.addStretch(1)
        self.lbl_count = QLabel("0 个")
        theme.muted(self.lbl_count)
        left_head.addWidget(self.lbl_count)
        lv.addLayout(left_head)
        self.chat_list = ChatList()
        self.chat_list.setItemDelegate(ChatDelegate(self.chat_list))
        lv.addWidget(self.chat_list, 1)
        split.addWidget(left)

        right = QFrame()
        right.setObjectName("card")
        rv = QVBoxLayout(right)
        rv.setContentsMargins(14, 14, 14, 12)
        rv.setSpacing(10)
        right_head = QHBoxLayout()
        right_head.setSpacing(6)
        self.lbl_title = QLabel("选择一个会话查看消息")
        theme.card_title(self.lbl_title)
        right_head.addWidget(self.lbl_title, 1)
        self.btn_hist = QPushButton("拉取历史")
        self.btn_more = QPushButton("加载更早")
        self.btn_read = QPushButton("标记已读")
        for b in (self.btn_hist, self.btn_more, self.btn_read):
            b.setMinimumHeight(30)
            right_head.addWidget(b)
        rv.addLayout(right_head)

        self.msg_view = MessageList()
        self.msg_view.setItemDelegate(BubbleDelegate(self.msg_view))
        self.msg_view.setSelectionMode(QAbstractItemView.SingleSelection)
        rv.addWidget(self.msg_view, 1)

        box = QHBoxLayout()
        box.setSpacing(10)
        self.composer = QPlainTextEdit()
        self.composer.setPlaceholderText("输入消息，Ctrl+Enter 发送…")
        self.composer.setMaximumHeight(86)
        self.composer.setMinimumHeight(52)
        self.btn_send = QPushButton("发送")
        self.btn_send.setProperty("variant", "primary")
        self.btn_send.setFixedWidth(82)
        self.btn_send.setMinimumHeight(52)
        box.addWidget(self.composer, 1)
        box.addWidget(self.btn_send)
        rv.addLayout(box)
        self.send_hint = QLabel("仅单条人工发送，不会自动投递")
        theme.muted(self.send_hint)
        self.send_hint.setAlignment(Qt.AlignRight)
        rv.addWidget(self.send_hint)
        split.addWidget(right)
        split.setSizes([310, 760])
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
        self.msg_view.linkClicked.connect(self._open_link)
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
        self.lbl_count.setText(f"{len(chats)} 个")
        keep = (self.chat or {}).get("id")
        self.chat_list.blockSignals(True)
        self.chat_list.clear()
        for c in chats:
            item = QListWidgetItem("")
            item.setData(Qt.UserRole, c)
            item.setSizeHint(QSize(self.chat_list.viewport().width(), 74))
            if self.account_filter is None:
                acc = self.backend.store.get_account(c["account_id"])
                if acc:
                    item.setToolTip(f"账号：{acc['label'] or acc['phone']}")
            self.chat_list.addItem(item)
        self.chat_list.blockSignals(False)
        self.chat_list.doItemsLayout()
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
        self.lbl_title.setText(f"搜索：“{keyword}” · {len(rows)} 条结果")
        self.msg_view.clear()
        self.search_results = rows
        for m in rows:
            chat = self.backend.store.get_chat(m["chat_id"])
            title = chat["title"] if chat else "会话"
            item = QListWidgetItem("")
            vm = dict(m)
            vm["_search_title"] = title
            item.setData(Qt.UserRole, vm)
            self.msg_view.addItem(item)
        self.msg_view.doItemsLayout()
        self.hint.setText(f"在本次缓存中找到 {len(rows)} 条包含“{keyword}”的消息")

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
            item = QListWidgetItem("")
            item.setData(Qt.UserRole, m)
            tips = []
            if find_links(m.get("text") or ""):
                tips.append("点击链接查看群资料并加入")
            if m.get("media_type"):
                tips.append("双击下载附件")
            if tips:
                item.setToolTip("；".join(tips))
            self.msg_view.addItem(item)
        self.msg_view.doItemsLayout()
        self.msg_view.scrollToBottom()
        QTimer.singleShot(0, self.msg_view.scrollToBottom)

    # ---------------- 链接 ----------------
    def _open_link(self, url: str, m: dict, retry: bool = False):
        account_id = int(m.get("account_id") or 0)
        if not account_id and self.chat:
            account_id = int(self.chat["account_id"])
        account = self.backend.store.get_account(account_id) if account_id else None
        if account is None:
            QMessageBox.information(self, "提示", "这条消息没有关联到具体账号。")
            return
        name = account["label"] or account["first_name"] or account["phone"]
        if account["status"] != "online":
            if retry:
                QMessageBox.warning(self, "无法查看",
                                    f"账号「{name}」仍未连接，请到“账号管理”里重新登录或启动。")
                return
            if QMessageBox.question(
                    self, "账号未连接",
                    f"账号「{name}」当前不在线，是否立即启动后再查看？"
            ) != QMessageBox.Yes:
                return
            self.hint.setText(f"正在启动账号「{name}」…")
            self.backend.run_bg(
                lambda: self.backend.manager.connect(account_id),
                lambda ok, err: self._after_connect(ok, err, url, m))
            return
        dlg = LinkPreviewDialog(self, self.backend, account, url)
        dlg.exec()
        if dlg.open_peer:
            self._select_peer(account_id, dlg.open_peer)

    def _after_connect(self, ok, error, url: str, m: dict):
        if error is not None or not ok:
            self.hint.setText(f"账号启动失败：{friendly_error(error) if error else '未知原因'}")
            return
        self.hint.setText("账号已启动")
        self._open_link(url, m, retry=True)

    def _select_peer(self, account_id: int, peer_id: int):
        if self.account_filter is not None and self.account_filter != account_id:
            for i in range(self.cb_account.count()):
                if self.cb_account.itemData(i) == account_id:
                    self.cb_account.setCurrentIndex(i)
                    break
        self.reload_chats()
        for i in range(self.chat_list.count()):
            chat = self.chat_list.item(i).data(Qt.UserRole) or {}
            if (chat.get("account_id") == account_id
                    and chat.get("peer_id") == peer_id):
                self.chat_list.setCurrentRow(i)
                return
        self.hint.setText("已加入，但会话列表还没刷新出来，点“同步会话”再试。")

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
        elif event_type == "settings_changed":
            self.chat_list.viewport().update()
            self.msg_view.viewport().update()
