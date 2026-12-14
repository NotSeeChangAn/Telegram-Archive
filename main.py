"""Telegram Archive 程序入口。

正常启动：QApplication + 主窗口 + 托盘。
更新模式（--update-apply）：独立进程里等待旧进程退出、校验、替换、重启与回滚。
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
import traceback
from logging.handlers import RotatingFileHandler

if "--selftest" in sys.argv and "QT_QPA_PLATFORM" not in os.environ:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

if __name__ == "__main__":
    if "--update-apply" in sys.argv:
        from tgarchive import updater

        idx = sys.argv.index("--update-apply")
        args = sys.argv[idx + 1:]
        def take(name: str, default: str = "") -> str:
            if name in args:
                i = args.index(name)
                if i + 1 < len(args):
                    return args[i + 1]
            return default

        code = updater.apply_update(take("--zip"), int(take("--pid", "0") or 0),
                                    take("--sha256"))
        sys.exit(code)

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from tgarchive import APP_TITLE, __version__
from tgarchive.bridge import Backend
from tgarchive.paths import data_dir, ensure_dirs
from tgarchive.single_instance import SingleInstance
from tgarchive.ui.icons import app_icon
from tgarchive.ui.main_window import MainWindow


def setup_logging():
    ensure_dirs()
    log_file = data_dir() / "app.log"
    handler = RotatingFileHandler(log_file, maxBytes=2 * 1024 * 1024,
                                 backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if sys.stderr is not None:
        stream = logging.StreamHandler()
        stream.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        root.addHandler(stream)


def excepthook(exc_type, exc, tb):
    logging.getLogger("uncaught").error(
        "".join(traceback.format_exception(exc_type, exc, tb)))


def main() -> int:
    setup_logging()
    sys.excepthook = excepthook
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "NotSeeChangAn.TelegramArchive.1")
        except Exception:  # noqa: BLE001
            pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName(APP_TITLE)
    app.setApplicationDisplayName(APP_TITLE)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)

    guard = None
    if "--selftest" not in sys.argv:
        # 同一份 Session 不能被两个进程同时使用，否则 Telegram 可能直接注销 auth key。
        guard = SingleInstance()
        if not guard.acquire():
            if not guard.signal_existing():
                QMessageBox.information(
                    None, APP_TITLE,
                    "程序已经在运行，请从系统托盘或任务栏打开已有窗口。")
            return 0

    backend = Backend()
    window = MainWindow(backend)
    if guard is not None:
        guard.set_activate(lambda: (
            window.showNormal(), window.raise_(), window.activateWindow()))
    try:
        (data_dir() / "startup_ok").write_text("ok\n", "utf-8")
    except OSError:
        pass
    if "--selftest" in sys.argv:
        print(f"selftest OK pages={window.stack.count()} version={__version__} "
              f"data={data_dir()}")
        backend.shutdown()
        return 0
    app.aboutToQuit.connect(backend.shutdown)
    window.show()
    code = app.exec()
    try:
        backend.shutdown()
    except Exception:  # noqa: BLE001
        pass
    return code


if __name__ == "__main__":
    sys.exit(main())
