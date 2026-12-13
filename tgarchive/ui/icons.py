"""程序图标：运行时绘制，避免额外资源文件。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPen, QPixmap


def app_icon(size: int = 256) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QBrush(QColor("#2563eb")))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(8, 8, size - 16, size - 16), size * 0.18, size * 0.18)
    p.setPen(QPen(QColor("#ffffff")))
    font = QFont("Microsoft YaHei", int(size * 0.34))
    font.setBold(True)
    p.setFont(font)
    p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, "档")
    p.setPen(QPen(QColor("#bfdbfe"), max(2, size // 64)))
    p.drawLine(int(size * 0.22), int(size * 0.74), int(size * 0.78), int(size * 0.74))
    p.end()
    return QIcon(pm)
