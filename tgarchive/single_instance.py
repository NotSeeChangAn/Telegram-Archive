"""同一份数据目录只允许运行一个实例，避免两个进程共用同一个 Session。

Telegram 的 auth key 被两个连接同时使用时，服务端可能直接注销这条会话，
表现为 AUTH_KEY_UNREGISTERED。这里用本地套接字 + 锁文件拦住第二个实例，
并把第二次启动转成“显示已有窗口”。
"""
from __future__ import annotations

import hashlib

from PySide6.QtCore import QLockFile
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from .paths import data_dir


class SingleInstance:
    def __init__(self):
        digest = hashlib.sha1(str(data_dir()).encode("utf-8")).hexdigest()[:16]
        self.name = f"TelegramArchive-{digest}"
        self.lock: QLockFile | None = None
        self.server: QLocalServer | None = None
        self._activate = None
        self._pending = False

    def acquire(self) -> bool:
        lock = QLockFile(str(data_dir() / "app.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(150):
            return False
        self.lock = lock

        server = QLocalServer()
        if not server.listen(self.name):
            # Windows 上通常是旧进程留下的管道；先尝试连接，连不上再清理。
            socket = QLocalSocket()
            socket.connectToServer(self.name)
            if socket.waitForConnected(500):
                socket.disconnectFromServer()
                lock.unlock()
                return False
            QLocalServer.removeServer(self.name)
            server = QLocalServer()
            if not server.listen(self.name):
                lock.unlock()
                return False
        self.server = server
        self.server.newConnection.connect(self._on_new_connection)
        return True

    def set_activate(self, callback):
        self._activate = callback
        if self._pending:
            self._pending = False
            callback()

    def _on_new_connection(self):
        if self.server is None:
            return
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.readAll()
            socket.disconnectFromServer()
        if self._activate is not None:
            self._activate()
        else:
            self._pending = True

    def signal_existing(self) -> bool:
        socket = QLocalSocket()
        socket.connectToServer(self.name)
        if not socket.waitForConnected(1000):
            return False
        socket.write(b"show")
        socket.flush()
        socket.waitForBytesWritten(500)
        socket.disconnectFromServer()
        return True
