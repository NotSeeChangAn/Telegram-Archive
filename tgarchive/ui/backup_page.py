"""数据管理：加密导出、导入恢复、跨电脑迁移与本地快照。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QScrollArea, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import backup
from ..paths import backups_dir, data_dir
from . import theme
from .widgets import human_size


def _card(title: str, desc: str) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(8)
    t = QLabel(title)
    t.setStyleSheet(theme.CARD_TITLE_QSS)
    lay.addWidget(t)
    d = QLabel(desc)
    d.setWordWrap(True)
    d.setStyleSheet(theme.MUTED_QSS)
    lay.addWidget(d)
    return frame, lay


class BackupPage(QWidget):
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
        scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        body = QWidget()
        body.setStyleSheet("background:transparent;")
        scroll.setWidget(body)
        outer.addWidget(scroll)
        root = QVBoxLayout(body)
        root.setContentsMargins(0, 0, 6, 0)
        root.setSpacing(14)

        head = QHBoxLayout()
        title = QLabel("数据管理")
        title.setStyleSheet(theme.TITLE_QSS)
        head.addWidget(title)
        head.addStretch(1)
        self.hint = QLabel(f"数据目录：{data_dir()}")
        self.hint.setStyleSheet(theme.MUTED_QSS)
        head.addWidget(self.hint)
        root.addLayout(head)

        # 导出
        exp, el = _card("导出加密备份",
                        "包含全部账号 Session、数据库、备注、分组与配置。"
                        "Session 使用 AES-256-GCM 加密，密钥由备份密码经 Argon2id 派生；"
                        "把 ZIP 拷到新电脑即可迁移。")
        row1 = QHBoxLayout()
        self.pwd_export = QLineEdit()
        self.pwd_export.setEchoMode(QLineEdit.Password)
        self.pwd_export.setPlaceholderText("设置备份密码（至少 6 位，导入时要用）")
        self.chk_proxy = QCheckBox("包含代理配置")
        row1.addWidget(self.pwd_export, 1)
        row1.addWidget(self.chk_proxy)
        el.addLayout(row1)
        row2 = QHBoxLayout()
        self.btn_export = QPushButton("选择位置并导出")
        self.btn_export.setProperty("variant", "primary")
        row2.addWidget(self.btn_export)
        row2.addStretch(1)
        el.addLayout(row2)
        root.addWidget(exp)

        # 导入
        imp, il = _card("从备份恢复 / 迁移到本机",
                        "导入前会先自动备份当前数据，并要求确认覆盖；"
                        "导入完成后程序会自动重启并重新检查账号连接状态。")
        row3 = QHBoxLayout()
        self.lbl_import = QLabel("尚未选择备份文件")
        self.lbl_import.setStyleSheet(theme.MUTED_QSS)
        self.btn_pick = QPushButton("选择备份 ZIP")
        row3.addWidget(self.btn_pick)
        row3.addWidget(self.lbl_import, 1)
        il.addLayout(row3)
        row4 = QHBoxLayout()
        self.pwd_import = QLineEdit()
        self.pwd_import.setEchoMode(QLineEdit.Password)
        self.pwd_import.setPlaceholderText("输入导出时设置的备份密码")
        self.btn_import = QPushButton("校验并恢复")
        row4.addWidget(self.pwd_import, 1)
        row4.addWidget(self.btn_import)
        il.addLayout(row4)
        root.addWidget(imp)

        # 本地快照
        local, ll = _card("本机快照", "自动备份按“设置”中的天数生成；"
                                    "导入前也会留存一份 pre_restore 快照。")
        row5 = QHBoxLayout()
        self.btn_make = QPushButton("立即备份本机")
        self.btn_restore_local = QPushButton("恢复选中快照")
        self.btn_refresh = QPushButton("刷新列表")
        row5.addWidget(self.btn_make)
        row5.addWidget(self.btn_restore_local)
        row5.addWidget(self.btn_refresh)
        row5.addStretch(1)
        ll.addLayout(row5)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["文件", "大小", "时间"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMaximumHeight(190)
        ll.addWidget(self.table)
        root.addWidget(local)
        root.addStretch(1)

        self.btn_export.clicked.connect(self.do_export)
        self.btn_pick.clicked.connect(self.pick_backup)
        self.btn_import.clicked.connect(self.do_import)
        self.btn_make.clicked.connect(self.make_local)
        self.btn_restore_local.clicked.connect(self.restore_local)
        self.btn_refresh.clicked.connect(self.reload_local)
        self.reload_local()

    # ---------------- 导出 ----------------
    def do_export(self):
        password = self.pwd_export.text().strip()
        if len(password) < 6:
            QMessageBox.warning(self, "密码太短", "备份密码至少 6 位。")
            return
        backups_dir().mkdir(parents=True, exist_ok=True)
        default = str(backups_dir() / "TelegramArchive_备份.zip")
        path, _ = QFileDialog.getSaveFileName(self, "导出加密备份", default,
                                             "ZIP 备份 (*.zip)")
        if not path:
            return
        self.btn_export.setEnabled(False)
        self.hint.setText("正在生成加密备份…")
        include_proxy = self.chk_proxy.isChecked()
        self.backend.run_bg(
            lambda: backup.export_backup(path, password, include_proxy),
            self._export_done)

    def _export_done(self, result, error):
        self.btn_export.setEnabled(True)
        if error is not None:
            QMessageBox.warning(self, "导出失败", str(error))
            self.hint.setText(f"导出失败：{error}")
            return
        self.hint.setText(f"已导出 {result['files']} 个条目，"
                          f"{human_size(result['size'])}")
        QMessageBox.information(self, "导出完成",
                                f"备份已保存：\n{result['path']}\n\n"
                                f"账号 Session：{result['sessions']} 个\n"
                                f"大小：{human_size(result['size'])}\n\n"
                                "请记住备份密码；没有密码无法恢复。")

    # ---------------- 导入 ----------------
    def pick_backup(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择备份文件", str(backups_dir()),
                                             "ZIP 备份 (*.zip)")
        if not path:
            return
        try:
            info = backup.inspect_backup(path)
        except backup.BackupError as e:
            QMessageBox.warning(self, "备份不可用", str(e))
            return
        self.backup_path = path
        self.lbl_import.setText(f"{Path(path).name} · 生成于 {info['created_at']} · "
                                f"{info['count']} 个条目 · {human_size(info['file_size'])}")
        QMessageBox.information(
            self, "备份校验通过",
            f"备份时间：{info['created_at']}\n条目数：{info['count']}\n\n"
            "恢复会覆盖本机现有账号与消息；程序会先自动备份当前数据。")

    def do_import(self):
        path = getattr(self, "backup_path", "")
        if not path:
            QMessageBox.information(self, "提示", "请先选择一个备份 ZIP。")
            return
        password = self.pwd_import.text().strip()
        if not password:
            QMessageBox.warning(self, "提示", "请输入备份密码。")
            return
        if QMessageBox.question(
                self, "确认恢复",
                "恢复会替换本机数据库与账号 Session。\n"
                "当前数据会先自动备份到 backups 目录。\n\n确定继续？") != QMessageBox.Yes:
            return
        self._begin_restore(path, password)

    def _begin_restore(self, path: str, password: str):
        self.btn_import.setEnabled(False)
        self.hint.setText("正在停止后台账号连接…")
        try:
            self.backend.manager.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.backend.store.close()
        except Exception:  # noqa: BLE001
            pass
        self.backend.run_bg(lambda: backup.restore_backup(path, password),
                            self._import_done)

    def restore_local(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            QMessageBox.information(self, "提示", "请先在列表中选择一个本机快照。")
            return
        row = rows[0].row()
        item = self.table.item(row, 0)
        if item is None:
            return
        path = item.data(Qt.UserRole)
        name = Path(path).name
        if name.startswith(("auto_", "pre_restore_", "manual_")):
            password = "local-manual" if name.startswith("manual_") else "auto-local"
        else:
            password = self.pwd_import.text().strip()
            if not password:
                QMessageBox.information(self, "提示", "请输入该备份的密码。")
                return
        if QMessageBox.question(
                self, "恢复本机快照",
                f"用「{name}」替换当前数据？\n当前数据会先自动备份。") != QMessageBox.Yes:
            return
        self._begin_restore(path, password)

    def _import_done(self, result, error):
        self.btn_import.setEnabled(True)
        if error is not None:
            msg = str(error)
            self.hint.setText(f"恢复失败：{msg}")
            QMessageBox.warning(
                self, "恢复失败",
                f"{msg}\n\n本机数据未被替换（或已保留 .db.bak），可重新启动后重试。")
            return
        QMessageBox.information(
            self, "恢复完成",
            f"已恢复 {result['sessions']} 个账号 Session。\n"
            f"恢复前快照：{result.get('pre_backup') or '（未生成）'}\n\n"
            "程序将自动重启并检查账号连接状态。")
        self.restart_app()

    def restart_app(self):
        args = sys.argv[1:]
        program = sys.executable
        ok, _pid = QProcess.startDetached(program, sys.argv, os.getcwd())
        if ok:
            from PySide6.QtWidgets import QApplication
            QApplication.instance().quit()
        else:
            QMessageBox.information(self, "提示", "请手动关闭并重新启动程序。")

    # ---------------- 本地快照 ----------------
    def make_local(self):
        try:
            path = backup.auto_backup({"backup_days": 0})
            if not path:
                from ..backup import export_backup
                from datetime import datetime
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                path = export_backup(backups_dir() / f"manual_{stamp}.zip",
                                     "local-manual", False)["path"]
            self.hint.setText(f"本机备份完成：{path}")
            self.reload_local()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "备份失败", str(e))

    def reload_local(self):
        rows = backup.list_local_backups()
        self.table.setRowCount(len(rows))
        for r, item in enumerate(rows):
            for c, text in enumerate((item["name"], human_size(item["size"]),
                                      item["mtime"])):
                cell = QTableWidgetItem(str(text))
                if c == 0:
                    cell.setData(Qt.UserRole, item["path"])
                self.table.setItem(r, c, cell)
        self.table.resizeColumnsToContents()
