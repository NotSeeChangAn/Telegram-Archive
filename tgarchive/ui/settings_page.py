"""设置：API 凭据、代理、主题、启动项、同步范围。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from ..autostart import is_enabled, set_enabled
from ..paths import settings_path
from . import theme


def _form() -> QFormLayout:
    f = QFormLayout()
    f.setContentsMargins(0, 6, 0, 0)
    f.setHorizontalSpacing(18)
    f.setVerticalSpacing(10)
    f.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    f.setFieldGrowthPolicy(QFormLayout.FieldsStayAtSizeHint)
    return f


class SettingsPage(QWidget):
    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        scroll.viewport().setStyleSheet("background:transparent;")
        scroll.verticalScrollBar().setStyleSheet(
            "QScrollBar:vertical{background:transparent;border:none;}"
            "QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}")
        scroll.setStyleSheet(
            "QScrollArea{background:transparent;border:none;}"
            "QScrollBar:vertical,QScrollBar:horizontal{background:transparent;}")
        body = QWidget()
        body.setStyleSheet("background:transparent;")
        scroll.setWidget(body)
        outer.addWidget(scroll)
        root = QVBoxLayout(body)
        root.setContentsMargins(0, 0, 6, 0)
        root.setSpacing(14)

        head = QHBoxLayout()
        title = QLabel("软件设置")
        title.setStyleSheet(theme.TITLE_QSS)
        head.addWidget(title)
        head.addStretch(1)
        self.hint = QLabel(f"配置文件：{settings_path()}")
        self.hint.setStyleSheet(theme.MUTED_QSS)
        head.addWidget(self.hint)
        root.addLayout(head)

        # API
        api_card = QFrame()
        api_card.setObjectName("card")
        al = QVBoxLayout(api_card)
        al.setContentsMargins(18, 16, 18, 16)
        t = QLabel("Telegram API 凭据")
        t.setStyleSheet(theme.CARD_TITLE_QSS)
        al.addWidget(t)
        tip = QLabel("在 my.telegram.org → API development tools 申请。api_hash 加密后保存在本机，"
                     "不会写进日志或上传。")
        tip.setWordWrap(True)
        tip.setStyleSheet(theme.MUTED_QSS)
        al.addWidget(tip)
        form = _form()
        self.api_id = QLineEdit()
        self.api_id.setPlaceholderText("例如 12345678")
        self.api_id.setMinimumWidth(320)
        self.api_id.setMaximumWidth(420)
        self.api_hash = QLineEdit()
        self.api_hash.setPlaceholderText("32 位十六进制字符串")
        self.api_hash.setEchoMode(QLineEdit.Password)
        self.api_hash.setMinimumWidth(320)
        self.api_hash.setMaximumWidth(420)
        form.addRow("api_id", self.api_id)
        form.addRow("api_hash", self.api_hash)
        al.addLayout(form)
        root.addWidget(api_card)

        # 网络与代理
        net = QFrame()
        net.setObjectName("card")
        nl = QVBoxLayout(net)
        nl.setContentsMargins(18, 16, 18, 16)
        t = QLabel("代理（可选）")
        t.setStyleSheet(theme.CARD_TITLE_QSS)
        nl.addWidget(t)
        nf = _form()
        self.proxy_type = QComboBox()
        self.proxy_type.addItem("不使用代理", "")
        self.proxy_type.addItem("SOCKS5", "socks5")
        self.proxy_type.addItem("HTTP", "http")
        self.proxy_type.setMinimumWidth(200)
        self.proxy_type.setMaximumWidth(220)
        self.proxy_host = QLineEdit()
        self.proxy_host.setPlaceholderText("127.0.0.1")
        self.proxy_host.setMinimumWidth(320)
        self.proxy_host.setMaximumWidth(420)
        self.proxy_port = QSpinBox()
        self.proxy_port.setRange(0, 65535)
        self.proxy_port.setValue(10808)
        self.proxy_port.setFixedWidth(140)
        self.proxy_user = QLineEdit()
        self.proxy_user.setMinimumWidth(320)
        self.proxy_user.setMaximumWidth(420)
        self.proxy_pass = QLineEdit()
        self.proxy_pass.setEchoMode(QLineEdit.Password)
        self.proxy_pass.setMinimumWidth(320)
        self.proxy_pass.setMaximumWidth(420)
        nf.addRow("类型", self.proxy_type)
        nf.addRow("地址", self.proxy_host)
        nf.addRow("端口", self.proxy_port)
        nf.addRow("用户名", self.proxy_user)
        nf.addRow("密码", self.proxy_pass)
        nl.addLayout(nf)
        root.addWidget(net)

        # 行为
        beh = QFrame()
        beh.setObjectName("card")
        bl = QVBoxLayout(beh)
        bl.setContentsMargins(18, 16, 18, 16)
        t = QLabel("界面与运行")
        t.setStyleSheet(theme.CARD_TITLE_QSS)
        bl.addWidget(t)
        bf = _form()
        self.theme_box = QComboBox()
        self.theme_box.addItem("浅色", "light")
        self.theme_box.addItem("深色", "dark")
        self.theme_box.setFixedWidth(200)
        self.close_tray = QCheckBox("关闭窗口后留在托盘，账号保持在线便于手动收发")
        self.autostart_box = QCheckBox("开机自动启动（登录后静默运行）")
        self.start_min = QCheckBox("启动时最小化到托盘")
        self.auto_restore = QCheckBox("启动后自动恢复已登录账号的连接")
        self.sync_dialogs = QSpinBox()
        self.sync_dialogs.setRange(10, 500)
        self.sync_dialogs.setValue(100)
        self.sync_dialogs.setFixedWidth(140)
        self.backup_days = QSpinBox()
        self.backup_days.setRange(0, 30)
        self.backup_days.setFixedWidth(140)
        bf.addRow("主题", self.theme_box)
        bf.addRow("", self.close_tray)
        bf.addRow("", self.autostart_box)
        bf.addRow("", self.start_min)
        bf.addRow("", self.auto_restore)
        bf.addRow("同步会话数量", self.sync_dialogs)
        bf.addRow("自动备份间隔（天）", self.backup_days)
        bl.addLayout(bf)
        self.btn_save = QPushButton("保存设置")
        self.btn_save.setProperty("variant", "primary")
        bl.addWidget(self.btn_save, alignment=Qt.AlignLeft)
        root.addWidget(beh)
        root.addStretch(1)

        self.btn_save.clicked.connect(self.save)
        self.theme_box.currentIndexChanged.connect(self._theme_preview)
        self.load()

    def _theme_preview(self, _index=None):
        mode = self.theme_box.currentData()
        if not mode or mode == self.backend.settings.get("theme"):
            return
        self.backend.save_settings({"theme": mode})
        self.backend.event.emit("settings_changed", {"theme": mode})

    def load(self):
        s = self.backend.settings
        self.api_id.setText(str(s.get("api_id") or ""))
        self.api_hash.setText(s.get("api_hash") or "")
        self.proxy_type.setCurrentIndex(max(0, self.proxy_type.findData(
            s.get("proxy_type") if s.get("proxy_enabled") else "")))
        self.proxy_host.setText(s.get("proxy_host") or "127.0.0.1")
        try:
            self.proxy_port.setValue(int(s.get("proxy_port") or 10808))
        except (TypeError, ValueError):
            pass
        self.proxy_user.setText(s.get("proxy_username") or "")
        self.proxy_pass.setText(s.get("proxy_password") or "")
        self.theme_box.setCurrentIndex(max(0, self.theme_box.findData(
            (s.get("theme") or "light").lower())))
        self.close_tray.setChecked(bool(s.get("close_to_tray", True)))
        self.auto_restore.setChecked(bool(s.get("auto_restore", True)))
        self.start_min.setChecked(bool(s.get("start_minimized", False)))
        self.autostart_box.setChecked(is_enabled())
        self.sync_dialogs.setValue(int(s.get("sync_dialog_limit", 100)))
        self.backup_days.setValue(int(s.get("backup_days", 7)))

    def save(self):
        api_id_text = self.api_id.text().strip()
        api_hash = self.api_hash.text().strip()
        if api_id_text and not api_id_text.isdigit():
            QMessageBox.warning(self, "格式错误", "api_id 必须是纯数字。")
            return
        if api_hash and len(api_hash) != 32:
            QMessageBox.warning(self, "格式错误", "api_hash 通常是 32 位字符。")
            return
        proxy_type = self.proxy_type.currentData()
        cfg = {
            "api_id": int(api_id_text or 0),
            "api_hash": api_hash,
            "proxy_enabled": bool(proxy_type),
            "proxy_type": proxy_type or "socks5",
            "proxy_host": self.proxy_host.text().strip() or "127.0.0.1",
            "proxy_port": int(self.proxy_port.value()),
            "proxy_username": self.proxy_user.text().strip(),
            "proxy_password": self.proxy_pass.text().strip(),
            "theme": self.theme_box.currentData(),
            "close_to_tray": self.close_tray.isChecked(),
            "start_minimized": self.start_min.isChecked(),
            "auto_restore": self.auto_restore.isChecked(),
            "sync_dialog_limit": int(self.sync_dialogs.value()),
            "backup_days": int(self.backup_days.value()),
        }
        self.backend.save_settings(cfg)
        self.backend.apply_network_settings()
        self.backend.event.emit("settings_changed", {"theme": cfg["theme"]})
        try:
            set_enabled(self.autostart_box.isChecked())
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "开机启动", f"设置失败：{e}")
        QMessageBox.information(self, "已保存", "设置已保存；部分网络设置下次连接生效。")
