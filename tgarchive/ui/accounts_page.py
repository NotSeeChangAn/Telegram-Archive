"""账号管理：添加、登录（验证码 / 二维码 / 两步验证）、启动与断开、删除。"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout,
    QHeaderView, QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..paths import session_path
from ..telegram.worker import friendly_error
from . import theme
from .widgets import AUTH_TEXT, STATUS_TEXT, mask_phone, short_time


class AddAccountDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("添加 Telegram 账号")
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.phone = QLineEdit()
        self.phone.setPlaceholderText("+8613800000000（含国家区号）")
        self.label = QLineEdit()
        self.label.setPlaceholderText("可选，例如：工作号")
        self.group = QLineEdit()
        self.group.setPlaceholderText("可选，例如：工作 / 生活")
        form.addRow("手机号", self.phone)
        form.addRow("备注", self.label)
        form.addRow("分组", self.group)
        lay.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("添加")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)


class CodeLoginDialog(QDialog):
    """手机号验证码登录，必要时追问两步验证密码。"""

    def __init__(self, parent, backend, account: dict):
        super().__init__(parent)
        self.backend = backend
        self.account = account
        self.setWindowTitle(f"验证码登录 · {account['phone']}")
        self.setMinimumWidth(420)
        self._code_sent = False
        lay = QVBoxLayout(self)
        self.hint = QLabel("点“获取验证码”后，Telegram 会给这个账号发送登录码。")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet(theme.MUTED_QSS)
        lay.addWidget(self.hint)

        row = QHBoxLayout()
        self.code = QLineEdit()
        self.code.setPlaceholderText("输入 5 位验证码")
        self.btn_send = QPushButton("获取验证码")
        self.btn_send.setProperty("variant", "primary")
        row.addWidget(self.code, 1)
        row.addWidget(self.btn_send)
        lay.addLayout(row)

        self.pwd = QLineEdit()
        self.pwd.setPlaceholderText("两步验证密码（如账号开启了两步验证）")
        self.pwd.setEchoMode(QLineEdit.Password)
        self.pwd.hide()
        lay.addWidget(self.pwd)

        self.btn_login = QPushButton("确认登录")
        self.btn_login.setEnabled(False)
        lay.addWidget(self.btn_login)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(theme.MUTED_QSS)
        lay.addWidget(self.status)

        self.btn_send.clicked.connect(self.send_code)
        self.btn_login.clicked.connect(self.login)

    def send_code(self):
        self.btn_send.setEnabled(False)
        self.status.setText("正在请求验证码…")
        self.backend.run_bg(lambda: self.backend.manager.request_code(self.account["id"]),
                            self._code_done)

    def _code_done(self, result, error):
        self.btn_send.setEnabled(True)
        if error is not None:
            self.status.setText(f"请求失败：{friendly_error(error)}")
            return
        self._code_sent = True
        self.btn_login.setEnabled(True)
        self.status.setText("验证码已发送，请查看 Telegram 客户端或短信。")

    def login(self):
        code = self.code.text().strip()
        password = self.pwd.text().strip()
        if not code:
            self.status.setText("请先输入验证码。")
            return
        self.btn_login.setEnabled(False)
        self.status.setText("正在登录…")
        self.backend.run_bg(
            lambda: self.backend.manager.submit_code(self.account["id"], code, password),
            self._login_done)

    def _login_done(self, result, error):
        self.btn_login.setEnabled(True)
        if error is not None:
            self.status.setText(f"登录失败：{friendly_error(error)}")
            return
        if result.get("need_password"):
            self.pwd.show()
            self.pwd.setFocus()
            self.status.setText("该账号开启了两步验证，请输入密码后再次点“确认登录”。")
            return
        if result.get("ok"):
            self.backend.event.emit("accounts_changed", {"account_id": self.account["id"]})
            self.accept()
            return
        self.status.setText("登录未完成，请重试。")


class QrLoginDialog(QDialog):
    """二维码登录；生成二维码并等待手机确认。"""

    def __init__(self, parent, backend, account: dict):
        super().__init__(parent)
        self.backend = backend
        self.account = account
        self.setWindowTitle(f"二维码登录 · {account['phone']}")
        self.setMinimumSize(420, 520)
        self._waiting = False
        lay = QVBoxLayout(self)
        tip = QLabel("打开手机 Telegram → 设置 → 设备 → 扫描二维码登录。")
        tip.setWordWrap(True)
        tip.setStyleSheet(theme.MUTED_QSS)
        lay.addWidget(tip)
        self.qr_label = QLabel("正在生成二维码…")
        self.qr_label.setAlignment(Qt.AlignCenter)
        self.qr_label.setMinimumHeight(300)
        lay.addWidget(self.qr_label, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(theme.MUTED_QSS)
        lay.addWidget(self.status)
        row = QHBoxLayout()
        self.btn_refresh = QPushButton("重新生成")
        self.btn_close = QPushButton("关闭")
        row.addWidget(self.btn_refresh)
        row.addWidget(self.btn_close)
        lay.addLayout(row)
        self.btn_refresh.clicked.connect(self.start_qr)
        self.btn_close.clicked.connect(self.reject)
        self.start_qr()

    def start_qr(self):
        self._waiting = False
        self.status.setText("正在生成二维码…")
        self.backend.run_bg(lambda: self.backend.manager.qr_start(self.account["id"]),
                            self._qr_ready)

    def _qr_ready(self, url, error):
        if error is not None:
            self.status.setText(f"生成失败：{friendly_error(error)}")
            return
        if not url:
            self.status.setText("该账号已登录，无需扫码。")
            self.accept()
            return
        self.qr_label.setPixmap(self._render(url))
        self.status.setText("请用手机 Telegram 扫描二维码…")
        self._waiting = True
        self.backend.run_bg(lambda: self.backend.manager.qr_wait(self.account["id"]),
                            self._qr_result)

    def _qr_result(self, result, error):
        self._waiting = False
        if error is not None:
            self.status.setText(f"等待扫码失败：{friendly_error(error)}")
            return
        if result.get("need_password"):
            text, ok = self._ask_password()
            if not ok:
                return
            self.status.setText("正在验证两步密码…")
            self.backend.run_bg(
                lambda: self.backend.manager.qr_password(self.account["id"], text),
                self._pwd_done)
            return
        if result.get("ok"):
            self.backend.event.emit("accounts_changed", {"account_id": self.account["id"]})
            self.accept()
            return
        if result.get("expired"):
            self.status.setText("二维码已过期，点“重新生成”再试。")
            return
        self.status.setText(f"扫码未完成：{result.get('error', '未知原因')}")

    def _pwd_done(self, result, error):
        if error is not None:
            self.status.setText(f"密码验证失败：{friendly_error(error)}")
            return
        if result.get("ok"):
            self.backend.event.emit("accounts_changed", {"account_id": self.account["id"]})
            self.accept()
        else:
            self.status.setText("两步验证未通过，请重新扫码。")

    def _ask_password(self) -> tuple[str, bool]:
        dlg = QDialog(self)
        dlg.setWindowTitle("两步验证")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("该账号开启了两步验证，请输入密码："))
        edit = QLineEdit()
        edit.setEchoMode(QLineEdit.Password)
        lay.addWidget(edit)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(dlg.accept)
        box.rejected.connect(dlg.reject)
        lay.addWidget(box)
        if dlg.exec() == QDialog.Accepted:
            return edit.text().strip(), True
        return "", False

    @staticmethod
    def _render(url: str) -> QPixmap:
        import qrcode
        qr = qrcode.QRCode(border=2, box_size=8)
        qr.add_data(url)
        qr.make(fit=True)
        matrix = qr.get_matrix()
        size = len(matrix)
        img = QImage(size, size, QImage.Format_RGB32)
        img.fill(QColor("#ffffff"))
        painter = QPainter(img)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#111827"))
        for y, row in enumerate(matrix):
            for x, on in enumerate(row):
                if on:
                    painter.drawRect(x, y, 1, 1)
        painter.end()
        return QPixmap.fromImage(img.scaled(300, 300, Qt.KeepAspectRatio,
                                            Qt.FastTransformation))


class AccountsPage(QWidget):
    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        head = QHBoxLayout()
        title = QLabel("账号管理")
        title.setStyleSheet(theme.TITLE_QSS)
        head.addWidget(title)
        head.addStretch(1)
        self.hint = QLabel("")
        self.hint.setStyleSheet(theme.MUTED_QSS)
        head.addWidget(self.hint)
        root.addLayout(head)

        bar = QHBoxLayout()
        self.btn_add = QPushButton("添加账号")
        self.btn_add.setProperty("variant", "primary")
        self.btn_code = QPushButton("登录 / 重新登录")
        self.btn_code.setToolTip(
            "手机端退出时只退出当前设备；如选择“终止其他会话”，"
            "这里的登录也会被 Telegram 一并注销。")
        self.btn_qr = QPushButton("二维码登录")
        self.btn_start = QPushButton("启动选中")
        self.btn_stop = QPushButton("断开选中")
        self.btn_del = QPushButton("删除账号")
        self.btn_del.setProperty("variant", "danger")
        self.btn_group = QPushButton("修改分组")
        self.btn_refresh = QPushButton("刷新")
        for b in (self.btn_add, self.btn_code, self.btn_qr, self.btn_start,
                  self.btn_stop, self.btn_del, self.btn_group, self.btn_refresh):
            bar.addWidget(b)
        bar.addStretch(1)
        root.addLayout(bar)

        self.table = QTableWidget(0, 11)
        self.table.setObjectName("innerTable")
        self.table.setHorizontalHeaderLabels([
            "备注", "分组", "手机号", "用户名", "登录状态", "连接状态",
            "最近连接", "最近断开", "未读", "最近消息", "异常原因"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        for col, width in ((0, 100), (1, 90), (2, 130), (3, 120), (4, 90),
                           (5, 90), (6, 110), (7, 110), (8, 46), (9, 180)):
            self.table.setColumnWidth(col, width)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(8)
        cl.addWidget(self.table, 1)
        root.addWidget(card, 1)

        self.footer = QLabel("账号 Session 保存在本机 data/sessions，登录凭证不会上传。")
        self.footer.setStyleSheet(theme.MUTED_QSS)
        root.addWidget(self.footer)

        self.btn_add.clicked.connect(self.add_account)
        self.btn_code.clicked.connect(self.login_code)
        self.btn_qr.clicked.connect(self.login_qr)
        self.btn_start.clicked.connect(self.start_account)
        self.btn_stop.clicked.connect(self.stop_account)
        self.btn_del.clicked.connect(self.delete_account)
        self.btn_group.clicked.connect(self.change_group)
        self.btn_refresh.clicked.connect(self.refresh)
        self.table.doubleClicked.connect(self.start_account)
        self.refresh()

    # ---------------- 数据 ----------------
    def refresh(self):
        accounts = self.backend.store.list_accounts()
        self.accounts = accounts
        self.table.setRowCount(len(accounts))
        for r, a in enumerate(accounts):
            latest = self.backend.store.latest_message(a["id"])
            latest_text = ""
            if latest:
                latest_text = f"{(latest['sender_name'] or '')}：{(latest['text'] or '')[:40]}"
            values = [
                a["label"] or "—", a["group_name"] or "—", mask_phone(a["phone"]),
                a["username"] or a["first_name"] or "—",
                AUTH_TEXT.get(a["auth_state"], a["auth_state"]),
                STATUS_TEXT.get(a["status"], a["status"]),
                short_time(a["last_connect_at"]), short_time(a["last_disconnect_at"]),
                str(self.backend.store.unread_total(a["id"])),
                latest_text, (a["last_error"] or "")[:80],
            ]
            for c, text in enumerate(values):
                item = QTableWidgetItem(str(text))
                if c == 5:
                    if a["status"] == "online":
                        item.setForeground(theme.color("SUCCESS"))
                    elif a["status"] in ("offline", "auth_required", "stopped"):
                        item.setForeground(theme.color("DANGER"))
                self.table.setItem(r, c, item)
        expired = sum(1 for a in self.accounts
                      if a["status"] == "auth_required"
                      or a["auth_state"] == "logged_out")
        if expired:
            self.hint.setText(
                f"共 {len(accounts)} 个账号 · {expired} 个未登录或登录已失效，"
                "选中后点“登录 / 重新登录”")
        else:
            self.hint.setText(f"共 {len(accounts)} 个账号")

    def _account(self, need=True) -> dict | None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self.accounts):
            if need:
                QMessageBox.information(self, "提示", "请先在列表中选择一个账号。")
            return None
        return self.accounts[row]

    # ---------------- 操作 ----------------
    def add_account(self):
        dlg = AddAccountDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        phone = dlg.phone.text().strip()
        if not phone:
            QMessageBox.warning(self, "提示", "手机号不能为空。")
            return
        if self.backend.store.find_account_by_phone(phone):
            QMessageBox.warning(self, "提示", "这个手机号已经添加过了。")
            return
        aid = self.backend.store.add_account(phone, dlg.label.text().strip(),
                                            dlg.group.text().strip())
        self.backend.store.update_account(
            aid, session_file=str(session_path(aid)) + ".session")
        self.refresh()

    def login_code(self):
        a = self._account()
        if a:
            CodeLoginDialog(self, self.backend, a).exec()
            self.refresh()

    def login_qr(self):
        a = self._account()
        if a:
            QrLoginDialog(self, self.backend, a).exec()
            self.refresh()

    def _selected(self) -> list[dict]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self.accounts[r] for r in rows if 0 <= r < len(self.accounts)]

    def start_account(self):
        accounts = self._selected() or ([self._account()] if self._account(False) else [])
        if not accounts:
            return
        if not self.backend.settings.get("api_id") or not self.backend.settings.get("api_hash"):
            QMessageBox.warning(self, "缺少 API 凭据",
                                "请先在“设置”填写 api_id 与 api_hash。")
            return
        self.btn_start.setEnabled(False)
        self.hint.setText(f"正在启动 {len(accounts)} 个账号…")

        def work():
            done = 0
            for a in accounts:
                try:
                    self.backend.manager.connect(a["id"])
                    done += 1
                except Exception as e:  # noqa: BLE001
                    self.backend.log("error", "账号", f"账号 {a['id']} 连接失败：{e}")
            return done

        self.backend.run_bg(work, self._batch_connect_done)

    def _batch_connect_done(self, done, error):
        self.btn_start.setEnabled(True)
        self.hint.setText(f"启动流程完成：{done or 0} 个账号")
        self.refresh()

    def stop_account(self):
        accounts = self._selected()
        if not accounts:
            return
        for a in accounts:
            self.backend.manager.stop_account(a["id"])
        self.refresh()

    def change_group(self):
        accounts = self._selected()
        if not accounts:
            return
        current = accounts[0].get("group_name") or ""
        text, ok = QInputDialog.getText(self, "修改分组",
                                        f"为选中的 {len(accounts)} 个账号设置分组：",
                                        text=current)
        if not ok:
            return
        for a in accounts:
            self.backend.store.update_account(a["id"], group_name=text.strip())
        self.refresh()

    def delete_account(self):
        a = self._account()
        if not a:
            return
        if QMessageBox.question(self, "删除账号",
                                f"确定删除「{a['label'] or mask_phone(a['phone'])}」？\n"
                                "该账号的本地消息与会话也会一起删除，Session 文件会被移除。") \
                != QMessageBox.Yes:
            return
        try:
            self.backend.manager.stop_account(a["id"])
        except Exception:  # noqa: BLE001
            pass
        self.backend.store.delete_account(a["id"])
        for suffix in ("", "-journal"):
            try:
                Path(str(session_path(a["id"])) + suffix).unlink(missing_ok=True)
            except OSError:
                pass
        self.refresh()

    def on_event(self, event_type: str, payload: dict):
        if event_type in ("account_state", "accounts_changed", "new_message",
                          "chats_synced", "message_sent"):
            QTimer.singleShot(0, self.refresh)
