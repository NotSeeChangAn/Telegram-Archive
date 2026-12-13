"""后台与界面之间的桥：QObject 信号 + 后台工作线程。"""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, Signal

from .settings import load_settings, proxy_of, save_settings
from .store import Store
from .telegram.manager import Manager

log = logging.getLogger(__name__)


class Backend(QObject):
    event = Signal(str, dict)
    update_progress = Signal(int, int)
    update_stage = Signal(str)
    _bg_done = Signal(object)

    def __init__(self, store: Store | None = None):
        super().__init__()
        self.settings = load_settings()
        self.store = store or Store()
        self._bg_done.connect(self._deliver)
        self.manager = Manager(self.store, self.settings, self._notify)
        self.manager.start()

    # ---------------- 事件 ----------------
    def _notify(self, event_type: str, payload: dict):
        try:
            self.event.emit(event_type, dict(payload))
        except Exception:  # noqa: BLE001
            log.exception("发送界面事件失败")

    def log(self, level: str, source: str, message: str):
        self.store.add_log(level, source, message)
        self._notify("log", {"level": level, "source": source, "message": message})

    # ---------------- 后台任务 ----------------
    def run_bg(self, fn, on_done=None):
        def work():
            result, error = None, None
            try:
                result = fn()
            except Exception as e:  # noqa: BLE001
                error = e
            if on_done is not None:
                self._bg_done.emit((on_done, result, error))
        t = threading.Thread(target=work, daemon=True)
        t.start()
        return t

    def _deliver(self, payload):
        on_done, result, error = payload
        try:
            on_done(result, error)
        except Exception:  # noqa: BLE001
            log.exception("回调失败")

    # ---------------- 设置 ----------------
    def save_settings(self, cfg: dict):
        self.settings.update(cfg)
        save_settings(self.settings)
        self.manager.settings = self.settings

    def apply_network_settings(self):
        """代理变更后重建客户端（下一次连接生效）。"""
        self.manager.settings = self.settings
        for h in list(self.manager.handles.values()):
            h.proxy = proxy_of(self.settings)

    # ---------------- 生命周期 ----------------
    def shutdown(self):
        try:
            self.manager.stop()
        except Exception:  # noqa: BLE001
            log.exception("停止后台失败")
        try:
            self.store.close()
        except Exception:  # noqa: BLE001
            pass
