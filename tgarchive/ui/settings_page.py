"""设置：API 凭据、代理、主题、启动项、同步范围、远程更新。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QProgressBar, QPushButton, QScrollArea, QSpinBox, QVBoxLayout,
    QWidget,
)

from .. import __version__, updater
from ..autostart import is_enabled, set_enabled
from ..paths import data_dir, settings_path
from ..settings import encode_secret
from . import theme


class SettingsPage(QWidget):
    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        self.update_info = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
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
        form = QFormLayout()
        self.api_id = QLineEdit()
        self.api_id.setPlaceholderText("例如 12345678")
        self.api_hash = QLineEdit()
        self.api_hash.setPlaceholderText("32 位十六进制字符串")
        self.api_hash.setEchoMode(QLineEdit.Password)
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
        nf = QFormLayout()
        self.proxy_type = QComboBox()
        self.proxy_type.addItem("不使用代理", "")
        self.proxy_type.addItem("SOCKS5", "socks5")
        self.proxy_type.addItem("HTTP", "http")
        self.proxy_host = QLineEdit()
        self.proxy_host.setPlaceholderText("127.0.0.1")
        self.proxy_port = QSpinBox()
        self.proxy_port.setRange(0, 65535)
        self.proxy_port.setValue(10808)
        self.proxy_user = QLineEdit()
        self.proxy_pass = QLineEdit()
        self.proxy_pass.setEchoMode(QLineEdit.Password)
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
        bf = QFormLayout()
        self.theme_box = QComboBox()
        self.theme_box.addItem("浅色", "light")
        self.theme_box.addItem("深色", "dark")
        self.close_tray = QCheckBox("关闭窗口后留在托盘，后台继续收消息")
        self.autostart_box = QCheckBox("开机自动启动（登录后静默运行）")
        self.start_min = QCheckBox("启动时最小化到托盘")
        self.auto_restore = QCheckBox("启动后自动恢复已登录账号的连接")
        self.sync_dialogs = QSpinBox()
        self.sync_dialogs.setRange(10, 500)
        self.sync_dialogs.setValue(100)
        self.backup_days = QSpinBox()
        self.backup_days.setRange(0, 30)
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

        # 更新
        upd = QFrame()
        upd.setObjectName("card")
        ul = QVBoxLayout(upd)
        ul.setContentsMargins(18, 16, 18, 16)
        row = QHBoxLayout()
        t = QLabel("版本与更新")
        t.setStyleSheet(theme.CARD_TITLE_QSS)
        row.addWidget(t)
        row.addStretch(1)
        self.lbl_version = QLabel(f"当前版本 {__version__}")
        self.lbl_version.setStyleSheet(theme.MUTED_QSS)
        row.addWidget(self.lbl_version)
        ul.addLayout(row)
        self.lbl_update = QLabel("从 GitHub Releases 检查正式版本；不会自动安装预发布版。")
        self.lbl_update.setWordWrap(True)
        self.lbl_update.setStyleSheet(theme.MUTED_QSS)
        ul.addWidget(self.lbl_update)
        uform = QFormLayout()
        self.up_owner = QLineEdit()
        self.up_owner.setPlaceholderText("GitHub 用户名 / 组织")
        self.up_repo = QLineEdit()
        self.up_repo.setPlaceholderText("仓库名")
        self.up_token = QLineEdit()
        self.up_token.setEchoMode(QLineEdit.Password)
        self.up_token.setPlaceholderText("私有仓库只读令牌（可留空）")
        self.up_proxy = QLineEdit()
        self.up_proxy.setPlaceholderText("更新代理，例如 http://127.0.0.1:10808（可留空）")
        uform.addRow("Owner", self.up_owner)
        uform.addRow("Repository", self.up_repo)
        uform.addRow("令牌", self.up_token)
        uform.addRow("代理", self.up_proxy)
        ul.addLayout(uform)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.hide()
        ul.addWidget(self.progress)
        urow = QHBoxLayout()
        self.btn_check = QPushButton("检查更新")
        self.btn_install = QPushButton("下载并安装")
        self.btn_install.setProperty("variant", "primary")
        self.btn_install.setEnabled(False)
        urow.addWidget(self.btn_check)
        urow.addWidget(self.btn_install)
        urow.addStretch(1)
        ul.addLayout(urow)
        root.addWidget(upd)
        root.addStretch(1)

        self.btn_save.clicked.connect(self.save)
        self.btn_check.clicked.connect(self.check_update)
        self.btn_install.clicked.connect(self.install_update)
        self.load()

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
        self.up_owner.setText(s.get("update_owner") or "NotSeeChangAn")
        self.up_repo.setText(s.get("update_repo") or "Telegram-Archive")
        self.up_token.setText(s.get("update_token") or "")
        self.up_proxy.setText(s.get("update_proxy") or "")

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
            "update_owner": self.up_owner.text().strip() or "NotSeeChangAn",
            "update_repo": self.up_repo.text().strip() or "Telegram-Archive",
            "update_token": self.up_token.text().strip(),
            "update_proxy": self.up_proxy.text().strip(),
        }
        self.backend.save_settings(cfg)
        self.backend.apply_network_settings()
        self.backend.event.emit("settings_changed", {"theme": cfg["theme"]})
        try:
            set_enabled(self.autostart_box.isChecked())
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "开机启动", f"设置失败：{e}")
        QMessageBox.information(self, "已保存", "设置已保存；部分网络设置下次连接生效。")

    # ---------------- 更新 ----------------
    def check_update(self):
        self.btn_check.setEnabled(False)
        self.lbl_update.setText("正在检查 GitHub 最新正式版本…")
        self.backend.run_bg(lambda: updater.check_update(self.backend.settings),
                            self._check_done)

    def _check_done(self, info, error):
        self.btn_check.setEnabled(True)
        if error is not None:
            self.lbl_update.setText(f"检查失败：{error}")
            return
        self.update_info = info
        if not info["has_update"]:
            self.lbl_update.setText(f"已是最新版本（{info['current']}）。")
            self.btn_install.setEnabled(False)
            return
        asset = info.get("asset")
        size = asset["size"] if asset else 0
        self.lbl_update.setText(
            f"发现新版本 {info['latest']}（当前 {info['current']}），"
            f"更新包 {size / 1048576:.1f} MB。\n{info['notes'][:400]}")
        self.btn_install.setEnabled(bool(asset))

    def install_update(self):
        if not self.update_info or not self.update_info.get("asset"):
            return
        if QMessageBox.question(
                self, "安装更新",
                "将下载并校验更新包，然后由独立更新进程替换程序文件。\n"
                "账号数据、Session 与数据库不会被删除。\n\n现在安装？") != QMessageBox.Yes:
            return
        self.btn_install.setEnabled(False)
        self.progress.show()
        self.progress.setValue(0)
        asset = self.update_info["asset"]
        token = self.backend.settings.get("update_token") or ""

        def on_progress(done, total):
            if total:
                self.progress.setValue(int(done * 100 / total))
                self.lbl_update.setText(f"正在下载 {done // 1048576} / "
                                        f"{total // 1048576} MB")

        def work():
            path = updater.download(asset, self.backend.settings, on_progress, token)
            updater.verify_zip(path)
            return path, asset.get("digest", "")

        self.backend.run_bg(work, self._download_done)

    def _download_done(self, result, error):
        if error is not None:
            self.progress.hide()
            self.btn_install.setEnabled(True)
            self.lbl_update.setText(f"下载失败：{error}")
            return
        path, sha = result
        self.lbl_update.setText("校验通过，正在启动独立更新进程…")
        try:
            updater.launch_helper(path, sha)
        except Exception as e:  # noqa: BLE001
            self.lbl_update.setText(f"启动更新进程失败：{e}")
            self.btn_install.setEnabled(True)
            return
        QMessageBox.information(self, "更新已开始",
                                "更新进程会在本程序退出后替换文件并自动重启新版本。\n"
                                "如新版本启动失败，会自动回滚。")
        from PySide6.QtWidgets import QApplication
        QTimer.singleShot(500, QApplication.instance().quit)
