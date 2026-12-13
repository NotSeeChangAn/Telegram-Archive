"""主窗口：侧边导航、页面切换、托盘与后台生命周期。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QStackedWidget, QSystemTrayIcon,
    QVBoxLayout, QWidget,
)

from .. import __version__, backup
from . import theme
from .about_page import AboutPage
from .accounts_page import AccountsPage
from .archive_page import ArchivePage
from .backup_page import BackupPage
from .dashboard_page import DashboardPage
from .icons import app_icon
from .monitor_page import MonitorPage
from .settings_page import SettingsPage

NAV = ("仪表盘", "账号管理", "消息查看", "连接监控", "账号数据", "软件设置", "关于")
PAGE_ATTRS = ("dashboard", "accounts", "archive", "monitor", "backup", "settings", "about")


class MainWindow(QMainWindow):
    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        self.setWindowTitle("Telegram 账号助手")
        self.resize(1280, 820)
        self.setMinimumSize(1040, 680)
        self.setWindowIcon(app_icon())
        self._quitting = False
        theme.set_mode(backend.settings.get("theme", "light"))
        self._build_ui()
        self._build_tray()
        self._apply_theme()
        backend.event.connect(self._on_event)
        QTimer.singleShot(200, self._after_start)

    # ---------------- 界面 ----------------
    def _build_ui(self):
        central = QWidget()
        central.setObjectName("content")
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(216)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 22, 12, 16)
        sl.setSpacing(4)
        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 8, 0)
        brand.setSpacing(10)
        ico = QLabel()
        ico.setPixmap(app_icon().pixmap(30, 30))
        brand.addWidget(ico)
        names = QVBoxLayout()
        names.setSpacing(1)
        logo = QLabel("Telegram 账号")
        logo.setObjectName("brand")
        names.addWidget(logo)
        sub = QLabel("本地登录 · 手动收发")
        sub.setObjectName("brandSub")
        names.addWidget(sub)
        brand.addLayout(names)
        brand.addStretch(1)
        sl.addLayout(brand)
        sl.addSpacing(18)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFocusPolicy(Qt.NoFocus)
        for name in NAV:
            item = QListWidgetItem(name)
            item.setSizeHint(item.sizeHint().expandedTo(
                self.nav.sizeHintForRow(0) and item.sizeHint()))
            self.nav.addItem(item)
        sl.addWidget(self.nav, 1)
        self.lbl_status = QLabel("  后台运行中")
        self.lbl_status.setObjectName("version")
        sl.addWidget(self.lbl_status)
        ver = QLabel(f"  v{__version__}")
        ver.setObjectName("version")
        sl.addWidget(ver)
        lay.addWidget(side)

        self.stack = QStackedWidget()
        self.stack.setContentsMargins(28, 24, 30, 20)
        self.dashboard = DashboardPage(self.backend)
        self.accounts = AccountsPage(self.backend)
        self.archive = ArchivePage(self.backend)
        self.monitor = MonitorPage(self.backend)
        self.backup = BackupPage(self.backend)
        self.settings = SettingsPage(self.backend)
        self.about = AboutPage(self.backend)
        for page in (self.dashboard, self.accounts, self.archive, self.monitor,
                     self.backup, self.settings, self.about):
            self.stack.addWidget(page)
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

    def _build_tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip("Telegram 账号助手")
        menu = QMenu()
        show = QAction("显示主界面", self)
        show.triggered.connect(self.showNormal)
        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self.quit_app)
        menu.addAction(show)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_clicked)
        self.tray.show()

    def _tray_clicked(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            if self.isVisible() and not self.isMinimized():
                self.hide()
            else:
                self.showNormal()
                self.raise_()
                self.activateWindow()

    def _apply_theme(self):
        theme.set_mode(self.backend.settings.get("theme", "light"))
        theme.apply(self)

    def _after_start(self):
        if self.backend.settings.get("start_minimized"):
            self.hide()
        if self.backend.settings.get("auto_restore", True):
            QTimer.singleShot(3000, self._auto_restore)
        self.backend.run_bg(lambda: backup.auto_backup(self.backend.settings),
                            lambda result, error: None)

    def _auto_restore(self):
        accounts = [a for a in self.backend.store.list_accounts()
                    if a["auth_state"] == "logged_in"]
        if not accounts or not self.backend.settings.get("api_id"):
            return
        self.backend.manager.restore_connections()

    # ---------------- 事件 ----------------
    def _on_event(self, event_type: str, payload: dict):
        for attr in PAGE_ATTRS:
            page = getattr(self, attr, None)
            handler = getattr(page, "on_event", None)
            if handler:
                try:
                    handler(event_type, payload)
                except Exception:  # noqa: BLE001
                    pass
        if event_type == "settings_changed":
            self._apply_theme()
        if event_type == "new_message" and not self.isVisible():
            sender = payload.get("sender_name") or payload.get("title") or "新消息"
            text = (payload.get("text") or "[附件]")[:80]
            self.tray.showMessage("Telegram 账号助手", f"{sender}：{text}",
                                  QSystemTrayIcon.Information, 5000)

    # ---------------- 关闭 ----------------
    def closeEvent(self, event: QCloseEvent):
        if self._quitting or not self.backend.settings.get("close_to_tray", True):
            self.backend.shutdown()
            self.tray.hide()
            event.accept()
            QApplication.instance().quit()
            return
        event.ignore()
        self.hide()
        self.tray.showMessage("Telegram 账号助手", "已最小化到托盘，账号仍在后台接收消息。",
                              QSystemTrayIcon.Information, 3000)

    def quit_app(self):
        self._quitting = True
        self.close()
