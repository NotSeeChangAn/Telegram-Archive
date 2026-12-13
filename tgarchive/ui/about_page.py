"""关于与版本更新。"""
from __future__ import annotations

import webbrowser

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QMessageBox, QProgressBar,
    QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from .. import __version__, updater
from ..paths import data_dir
from . import theme


class AboutPage(QWidget):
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

        title = QLabel("关于与更新")
        title.setStyleSheet(theme.TITLE_QSS)
        root.addWidget(title)

        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(8)
        name = QLabel("Telegram 账号助手")
        name.setStyleSheet("font-size:18px;font-weight:700;")
        lay.addWidget(name)
        ver = QLabel(f"版本 {__version__} · Windows 本地多账号登录管理")
        ver.setStyleSheet(theme.MUTED_QSS)
        lay.addWidget(ver)
        desc = QLabel(
            "保存多个 Telegram 账号的登录凭证，连接后可查看各账号的会话和消息，"
            "需要时由你本人手动发送。\n"
            "程序不把聊天记录写入数据库，退出后消息缓存即清空；"
            "导出包只含账号登录信息，迁移到新电脑后无需重新输入验证码。")
        desc.setWordWrap(True)
        lay.addWidget(desc)
        directory = QLabel(f"数据目录：{data_dir()}")
        directory.setStyleSheet(theme.MUTED_QSS)
        directory.setWordWrap(True)
        lay.addWidget(directory)

        row = QHBoxLayout()
        self.btn_repo = QPushButton("打开 GitHub 仓库")
        self.btn_data = QPushButton("打开数据目录")
        row.addWidget(self.btn_repo)
        row.addWidget(self.btn_data)
        row.addStretch(1)
        lay.addLayout(row)
        root.addWidget(card)

        # 版本与更新（从设置页整体搬到这里）
        upd = QFrame()
        upd.setObjectName("card")
        ul = QVBoxLayout(upd)
        ul.setContentsMargins(18, 16, 18, 16)
        ul.setSpacing(8)
        head = QHBoxLayout()
        t = QLabel("版本与更新")
        t.setStyleSheet(theme.CARD_TITLE_QSS)
        head.addWidget(t)
        head.addStretch(1)
        self.lbl_version = QLabel(f"当前版本 {__version__}")
        self.lbl_version.setStyleSheet(theme.MUTED_QSS)
        head.addWidget(self.lbl_version)
        ul.addLayout(head)
        hint = QLabel(
            "内置更新源：自动检查 GitHub 正式版本；没有 VPN 时使用内置镜像，"
            "优先下载轻量补丁。无需填写仓库、令牌或代理。")
        hint.setWordWrap(True)
        hint.setStyleSheet(theme.MUTED_QSS)
        ul.addWidget(hint)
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
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(theme.MUTED_QSS)
        ul.addWidget(self.status)
        root.addWidget(upd)

        note = QLabel("账号 Session 属于敏感登录凭证：导出账号包必须设密码，"
                      "日志中不会打印完整 Session，也不会把账号数据上传到 GitHub。")
        note.setWordWrap(True)
        note.setStyleSheet(theme.MUTED_QSS)
        root.addWidget(note)
        root.addStretch(1)

        self.btn_repo.clicked.connect(
            lambda: webbrowser.open("https://github.com/NotSeeChangAn/Telegram-Archive"))
        self.btn_data.clicked.connect(lambda: webbrowser.open(str(data_dir())))
        self.btn_check.clicked.connect(self.check)
        self.btn_install.clicked.connect(self.install)
        self.backend.update_progress.connect(self._on_progress)
        self.backend.update_stage.connect(self._on_stage)

    def _on_progress(self, done: int, total: int):
        if total:
            self.progress.setRange(0, 100)
            self.progress.setValue(min(100, int(done * 100 / total)))
            self.status.setText(f"正在下载 {done // 1048576} / {total // 1048576} MB")
        else:
            self.progress.setRange(0, 0)
            self.status.setText(f"正在下载 {done // 1048576} MB")

    def _on_stage(self, text: str):
        self.status.setText(text)

    def _update_settings(self) -> dict:
        s = dict(self.backend.settings)
        s["update_owner"] = "NotSeeChangAn"
        s["update_repo"] = "Telegram-Archive"
        s["update_token"] = ""
        s["update_proxy"] = ""
        return s

    def check(self):
        self.btn_check.setEnabled(False)
        self.btn_install.setEnabled(False)
        self.status.setText("正在检查最新正式版本…")
        self.backend.run_bg(lambda: updater.check_update(self._update_settings()),
                            self._check_done)

    def _check_done(self, info, error):
        self.btn_check.setEnabled(True)
        if error is not None:
            self.status.setText(f"检查失败：{error}")
            return
        self.update_info = info
        if not info["has_update"]:
            self.status.setText(f"已是最新版本（{info['current']}）。")
            return
        asset = info.get("patch") or info.get("asset")
        size = asset["size"] if asset else 0
        kind = "轻量补丁" if info.get("patch") else "完整安装包"
        notes = (info.get("notes") or "").strip()
        self.status.setText(
            f"发现新版本 {info['latest']}（当前 {info['current']}），"
            f"{kind} {size / 1048576:.1f} MB。"
            + (f"\n{notes[:300]}" if notes else ""))
        self.btn_install.setEnabled(bool(asset))

    def install(self):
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
        self.status.setText("准备下载…")
        info = self.update_info
        token = ""
        settings = self._update_settings()

        def work():
            patch = info.get("patch")
            full = info.get("asset")
            if patch:
                try:
                    path = updater.download(
                        patch, settings, self.backend.update_progress.emit, token,
                        status=self.backend.update_stage.emit)
                    updater.patch_manifest(path)
                    return path, patch.get("digest", "")
                except Exception as e:  # noqa: BLE001
                    self.backend.update_stage.emit(
                        f"补丁不可用（{e}），改下完整安装包…")
            if not full:
                raise updater.UpdateError("没有可下载的更新包。")
            path = updater.download(
                full, settings, self.backend.update_progress.emit, token,
                status=self.backend.update_stage.emit)
            updater.verify_zip(path)
            return path, full.get("digest", "")

        self.backend.run_bg(work, self._download_done)

    def _download_done(self, result, error):
        if error is not None:
            self.progress.hide()
            self.btn_install.setEnabled(True)
            self.status.setText(f"下载失败：{error}")
            return
        path, sha = result
        self.status.setText("校验通过，正在启动独立更新进程…")
        try:
            updater.launch_helper(path, sha)
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"启动更新进程失败：{e}")
            self.btn_install.setEnabled(True)
            return
        QMessageBox.information(self, "更新已开始",
                                "更新进程会在本程序退出后替换文件并自动重启新版本。\n"
                                "如新版本启动失败，会自动回滚。")
        QTimer.singleShot(500, QApplication.instance().quit)
