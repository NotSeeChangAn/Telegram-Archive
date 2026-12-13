"""浅色 / 深色主题与全局样式。"""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QApplication, QWidget

LIGHT = {
    "BG": "#f5f7fb", "SURFACE": "#ffffff", "BORDER": "#e4e8f0",
    "TEXT": "#111827", "MUTED": "#6b7280", "PRIMARY": "#2563eb",
    "PRIMARY_SOFT": "#eff4ff", "DANGER": "#dc2626", "SUCCESS": "#15803d",
    "HOVER": "#f2f5fa", "HEADER": "#f8fafc", "HEADER_TEXT": "#475569",
    "ALT": "#fbfcfe",
}
DARK = {
    "BG": "#0e1522", "SURFACE": "#161f2e", "BORDER": "#26344a",
    "TEXT": "#e5e9f0", "MUTED": "#94a3b8", "PRIMARY": "#60a5fa",
    "PRIMARY_SOFT": "#1c2c44", "DANGER": "#f87171", "SUCCESS": "#4ade80",
    "HOVER": "#1b2637", "HEADER": "#1a2434", "HEADER_TEXT": "#aebbd0",
    "ALT": "#192332",
}

MODE = "light"
P = dict(LIGHT)
QSS = ""
TITLE_QSS = ""
MUTED_QSS = ""
CARD_TITLE_QSS = ""


def _qss(p: dict) -> str:
    return f"""
QWidget {{ background: transparent; color: {p['TEXT']}; font-size: 13px;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif; }}
QMainWindow, QDialog {{ background: {p['BG']}; }}
QWidget#content {{ background: {p['BG']}; }}
QWidget#sidebar {{ background: {p['SURFACE']}; border-right: 1px solid {p['BORDER']}; }}
QLabel#brand {{ font-size: 16px; font-weight: 700; }}
QLabel#brandSub, QLabel#version {{ color: {p['MUTED']}; font-size: 11px; }}
QListWidget#nav {{ background: transparent; border: none; outline: none; }}
QListWidget#nav::item {{ height: 38px; padding-left: 18px; margin: 2px 10px;
    border-radius: 8px; color: {p['MUTED']}; }}
QListWidget#nav::item:hover {{ background: {p['HOVER']}; color: {p['TEXT']}; }}
QListWidget#nav::item:selected {{ background: {p['PRIMARY_SOFT']}; color: {p['PRIMARY']}; font-weight: 600; }}
QFrame#card {{ background: {p['SURFACE']}; border: 1px solid {p['BORDER']}; border-radius: 12px; }}
QPushButton {{ background: {p['SURFACE']}; border: 1px solid {p['BORDER']};
    border-radius: 7px; padding: 6px 13px; }}
QPushButton:hover {{ border-color: {p['PRIMARY']}; background: {p['HOVER']}; }}
QPushButton:pressed {{ background: {p['PRIMARY_SOFT']}; }}
QPushButton:disabled {{ color: {p['MUTED']}; background: {p['HOVER']}; }}
QPushButton[variant="primary"] {{ background: {p['PRIMARY']}; border-color: {p['PRIMARY']};
    color: #ffffff; font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ opacity: 0.9; }}
QPushButton[variant="danger"] {{ color: {p['DANGER']}; border-color: {p['DANGER']}; }}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {{
    background: {p['SURFACE']}; border: 1px solid {p['BORDER']}; border-radius: 7px;
    padding: 5px 8px; min-height: 22px;
    selection-background-color: {p['PRIMARY']}; selection-color: #fff; }}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {p['PRIMARY']}; }}
QComboBox QAbstractItemView {{ background: {p['SURFACE']}; border: 1px solid {p['BORDER']};
    selection-background-color: {p['PRIMARY_SOFT']}; color: {p['TEXT']}; }}
QTableWidget {{ background: {p['SURFACE']}; alternate-background-color: {p['ALT']};
    border: 1px solid {p['BORDER']}; border-radius: 10px; gridline-color: transparent;
    selection-background-color: {p['PRIMARY_SOFT']}; selection-color: {p['TEXT']}; }}
QHeaderView::section {{ background: {p['HEADER']}; color: {p['HEADER_TEXT']};
    padding: 8px 6px; border: none; border-bottom: 1px solid {p['BORDER']}; font-weight: 600; }}
QListWidget {{ background: {p['SURFACE']}; border: 1px solid {p['BORDER']};
    border-radius: 10px; padding: 4px; outline: none; }}
QListWidget::item {{ padding: 7px 8px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {p['PRIMARY_SOFT']}; color: {p['TEXT']}; }}
QTabWidget::pane {{ border: 1px solid {p['BORDER']}; border-radius: 8px; }}
QTabBar::tab {{ padding: 7px 16px; background: {p['SURFACE']}; border: 1px solid {p['BORDER']};
    border-bottom: none; border-top-left-radius: 6px; border-top-right-radius: 6px; }}
QTabBar::tab:selected {{ color: {p['PRIMARY']}; font-weight: 600; }}
QCheckBox {{ spacing: 8px; }}
QProgressBar {{ background: {p['HOVER']}; border: none; border-radius: 5px; height: 12px; text-align: center; }}
QProgressBar::chunk {{ background: {p['PRIMARY']}; border-radius: 5px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {p['BORDER']}; border-radius: 5px; min-height: 28px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QMenu {{ background: {p['SURFACE']}; border: 1px solid {p['BORDER']}; border-radius: 8px; padding: 5px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 5px; }}
QMenu::item:selected {{ background: {p['PRIMARY_SOFT']}; }}
QSplitter::handle {{ background: {p['BG']}; width: 8px; }}
"""


def set_mode(mode: str):
    global MODE, P, QSS, TITLE_QSS, MUTED_QSS, CARD_TITLE_QSS
    MODE = "dark" if str(mode).lower() == "dark" else "light"
    P = dict(DARK if MODE == "dark" else LIGHT)
    TITLE_QSS = f"font-size:22px;font-weight:700;color:{P['TEXT']};"
    MUTED_QSS = f"color:{P['MUTED']};font-size:12px;"
    CARD_TITLE_QSS = f"font-weight:700;font-size:14px;color:{P['TEXT']};"
    QSS = _qss(P)


def apply_font():
    app = QApplication.instance()
    if app is None:
        return
    f = app.font()
    f.setFamily("Microsoft YaHei UI")
    f.setPointSize(9)
    app.setFont(f)


def apply(widget: QWidget):
    apply_font()
    widget.setStyleSheet(QSS)


def color(key: str) -> QColor:
    return QColor(P.get(key, "#000000"))


def set_variant(button, variant: str):
    button.setProperty("variant", variant)
    button.style().unpolish(button)
    button.style().polish(button)


set_mode("light")
