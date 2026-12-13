"""关于与版本更新。"""
from __future__ import annotations

import webbrowser

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from .. import __version__, updater
from ..paths import data_dir
from . import theme


class AboutPage(QWidget):
    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        title = QLabel("关于 Telegram Archive")
        title.setStyleSheet(theme.TITLE_QSS)
        root.addWidget(title)

        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(8)
        name = QLabel("Telegram 消息存档")
        name.setStyleSheet("font-size:18px;font-weight:700;")
        lay.addWidget(name)
        ver = QLabel(f"版本 {__version__} · Windows 本地多账号消息存档")
        ver.setStyleSheet(theme.MUTED_QSS)
        lay.addWidget(ver)
        desc = QLabel(
            "把多个 Telegram 账号的会话与消息保存在本机，按账号、群组、频道分类浏览，"
            "需要时由你本人手动回复。\n"
            "程序不包含自动发送、群发、素材轮播或任何定时投递功能；"
            "所有网络请求都只用于读取消息和用户主动点击发送。")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        data = QLabel(f"数据目录：{data_dir()}")
        data.setStyleSheet(theme.MUTED_QSS)
        data.setWordWrap(True)
        lay.addWidget(data)

        row = QHBoxLayout()
        self.btn_check = QPushButton("检查更新")
        self.btn_repo = QPushButton("打开 GitHub 仓库")
        self.btn_data = QPushButton("打开数据目录")
        row.addWidget(self.btn_check)
        row.addWidget(self.btn_repo)
        row.addWidget(self.btn_data)
        row.addStretch(1)
        lay.addLayout(row)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(theme.MUTED_QSS)
        lay.addWidget(self.status)
        root.addWidget(card)

        note = QLabel("账号 Session 属于敏感登录凭证：导出备份必须设密码，"
                      "日志中不会打印完整 Session，也不会把账号数据上传到 GitHub。")
        note.setWordWrap(True)
        note.setStyleSheet(theme.MUTED_QSS)
        root.addWidget(note)
        root.addStretch(1)

        self.btn_check.clicked.connect(self.check)
        self.btn_repo.clicked.connect(
            lambda: webbrowser.open("https://github.com/NotSeeChangAn/Telegram-Archive"))
        self.btn_data.clicked.connect(lambda: webbrowser.open(str(data_dir())))

    def check(self):
        self.btn_check.setEnabled(False)
        self.status.setText("正在检查 GitHub Releases…")
        self.backend.run_bg(lambda: updater.check_update(self.backend.settings),
                            self._done)

    def _done(self, info, error):
        self.btn_check.setEnabled(True)
        if error is not None:
            self.status.setText(f"检查失败：{error}")
            return
        if info["has_update"]:
            self.status.setText(f"发现新版本 {info['latest']}，可在“软件设置”页下载安装。")
        else:
            self.status.setText(f"当前已是最新版本（{info['current']}）。")
