"""浅色 / 深色主题与全局样式。"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import (QApplication, QComboBox, QLabel, QStyle,
                               QStyledItemDelegate, QWidget)


class _ComboDelegate(QStyledItemDelegate):
    """下拉项自绘，避免系统主题在深色模式下把文字画成黑字。"""

    def __init__(self, parent, colors: dict):
        super().__init__(parent)
        self.colors = colors

    def paint(self, painter, option, index):
        selected = bool(option.state & QStyle.State_Selected)
        painter.save()
        painter.fillRect(option.rect,
                         QColor(self.colors["PRIMARY_SOFT"] if selected
                                else self.colors["SURFACE"]))
        painter.setPen(QColor(self.colors["TEXT"]))
        text = str(index.data(Qt.DisplayRole) or "")
        painter.drawText(option.rect.adjusted(10, 0, -8, 0),
                         Qt.AlignVCenter | Qt.AlignLeft, text)
        painter.restore()

    def sizeHint(self, option, index):
        s = super().sizeHint(option, index)
        return QSize(s.width() + 20, max(28, s.height()))

LIGHT = {
    "BG": "#f4f7fb", "SURFACE": "#ffffff", "BORDER": "#e2e8f0",
    "TEXT": "#0f172a", "MUTED": "#64748b", "PRIMARY": "#2563eb",
    "PRIMARY_SOFT": "#eaf2ff", "DANGER": "#dc2626", "SUCCESS": "#15803d",
    "HOVER": "#f7f9fd", "HEADER": "#f8fafc", "HEADER_TEXT": "#475569",
    "ALT": "#fbfcfe", "BUBBLE_IN": "#ffffff", "BUBBLE_OUT": "#2563eb",
    "BUBBLE_TEXT": "#0f172a", "BUBBLE_OUT_TEXT": "#ffffff",
    "SHADOW": "#dbe3ef",
}
DARK = {
    "BG": "#0b1220", "SURFACE": "#121b2b", "BORDER": "#22314a",
    "TEXT": "#e7edf7", "MUTED": "#94a3b8", "PRIMARY": "#4f9cf9",
    "PRIMARY_SOFT": "#162741", "DANGER": "#f87171", "SUCCESS": "#4ade80",
    "HOVER": "#172235", "HEADER": "#0f1929", "HEADER_TEXT": "#aebbd0",
    "ALT": "#0f1929", "BUBBLE_IN": "#182333", "BUBBLE_OUT": "#2563eb",
    "BUBBLE_TEXT": "#e7edf7", "BUBBLE_OUT_TEXT": "#ffffff",
    "SHADOW": "#060b14",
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
QLabel#brand {{ font-size: 16px; font-weight: 700; color: {p['TEXT']}; }}
QLabel#brandSub, QLabel#version {{ color: {p['MUTED']}; font-size: 11px; }}
QLabel[role="pageTitle"] {{ font-size: 24px; font-weight: 700; color: {p['TEXT']}; }}
QLabel[role="cardTitle"] {{ font-size: 14px; font-weight: 700; color: {p['TEXT']}; }}
QLabel[role="muted"] {{ color: {p['MUTED']}; font-size: 12px; }}
QLabel[role="metric"] {{ font-size: 26px; font-weight: 700; color: {p['TEXT']}; }}
QListWidget#nav {{ background: transparent; border: none; outline: none; }}
QListWidget#nav::item {{ height: 40px; padding-left: 16px; margin: 2px 8px;
    border-radius: 10px; color: {p['MUTED']}; }}
QListWidget#nav::item:hover {{ background: {p['HOVER']}; color: {p['TEXT']}; }}
QListWidget#nav::item:selected {{ background: {p['PRIMARY_SOFT']}; color: {p['PRIMARY']};
    font-weight: 600; border-left: 3px solid {p['PRIMARY']}; }}
QFrame#card {{ background: {p['SURFACE']}; border: 1px solid {p['BORDER']}; border-radius: 14px; }}
QFrame#toolbar {{ background: {p['SURFACE']}; border: 1px solid {p['BORDER']}; border-radius: 12px; }}
QPushButton {{ background: {p['SURFACE']}; border: 1px solid {p['BORDER']};
    border-radius: 8px; padding: 7px 15px; min-height: 22px; color: {p['TEXT']}; }}
QPushButton:hover {{ border-color: {p['PRIMARY']}; background: {p['HOVER']}; }}
QPushButton:pressed {{ background: {p['PRIMARY_SOFT']}; }}
QPushButton:disabled {{ color: {p['MUTED']}; background: {p['HOVER']}; }}
QPushButton[variant="primary"] {{ background: {p['PRIMARY']}; border-color: {p['PRIMARY']};
    color: #ffffff; font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ background: {p['PRIMARY']}; }}
QPushButton[variant="primary"]:disabled {{ background: {p['HOVER']}; color: {p['MUTED']};
    border-color: {p['BORDER']}; }}
QPushButton[variant="danger"] {{ color: {p['DANGER']}; border-color: {p['DANGER']}; }}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {{
    background: {p['SURFACE']}; border: 1px solid {p['BORDER']}; border-radius: 8px;
    padding: 7px 10px; min-height: 24px;
    selection-background-color: {p['PRIMARY']}; selection-color: #fff; }}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {p['PRIMARY']}; }}
QComboBox::drop-down {{ width: 24px; border: none; }}
QComboBox QAbstractItemView {{ background-color: {p['SURFACE']}; color: {p['TEXT']};
    border: 1px solid {p['BORDER']}; outline: 0;
    selection-background-color: {p['PRIMARY_SOFT']}; selection-color: {p['TEXT']}; }}
QComboBox QAbstractItemView::item {{ background-color: {p['SURFACE']}; color: {p['TEXT']};
    padding: 7px 10px; min-height: 24px; }}
QComboBox QAbstractItemView::item:selected {{ background-color: {p['PRIMARY_SOFT']};
    color: {p['TEXT']}; }}
QListView {{ background: {p['SURFACE']}; color: {p['TEXT']};
    border: 1px solid {p['BORDER']}; outline: 0; }}
QTableWidget {{ background: {p['SURFACE']}; alternate-background-color: {p['ALT']};
    border: 1px solid {p['BORDER']}; border-radius: 12px; gridline-color: transparent;
    selection-background-color: {p['PRIMARY_SOFT']}; selection-color: {p['TEXT']}; }}
QTableWidget#innerTable {{ background: transparent; border: none; border-radius: 0; }}
QTableWidget::item {{ padding: 7px 8px; }}
QHeaderView::section {{ background: {p['HEADER']}; color: {p['HEADER_TEXT']};
    padding: 10px 8px; border: none; border-bottom: 1px solid {p['BORDER']}; font-weight: 600; }}
QListWidget {{ background: {p['SURFACE']}; border: 1px solid {p['BORDER']};
    border-radius: 12px; padding: 4px; outline: none; }}
QListWidget::item {{ padding: 7px 8px; border-radius: 8px; }}
QListWidget::item:selected {{ background: {p['PRIMARY_SOFT']}; color: {p['TEXT']}; }}
QListWidget#chatList, QListWidget#messageList, QListWidget#plainList {{
    background: transparent; border: none; padding: 0; }}
QListWidget#chatList::item, QListWidget#messageList::item {{
    background: transparent; border: none; padding: 0; }}
QListWidget#chatList::item:selected, QListWidget#messageList::item:selected {{
    background: transparent; }}
QListWidget#plainList::item {{ padding: 8px 6px; border-radius: 8px; }}
QListWidget#plainList::item:selected {{ background: {p['PRIMARY_SOFT']}; }}
QTabWidget::pane {{ border: 1px solid {p['BORDER']}; border-radius: 10px; }}
QTabBar::tab {{ padding: 8px 16px; background: {p['SURFACE']}; border: 1px solid {p['BORDER']};
    border-bottom: none; border-top-left-radius: 8px; border-top-right-radius: 8px; }}
QTabBar::tab:selected {{ color: {p['PRIMARY']}; font-weight: 600; }}
QCheckBox {{ spacing: 8px; }}
QProgressBar {{ background: {p['HOVER']}; border: none; border-radius: 5px; height: 10px;
    text-align: center; }}
QProgressBar::chunk {{ background: {p['PRIMARY']}; border-radius: 5px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p['BORDER']}; border-radius: 5px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {p['MUTED']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p['BORDER']}; border-radius: 5px; min-width: 32px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
QMenu {{ background: {p['SURFACE']}; border: 1px solid {p['BORDER']}; border-radius: 10px;
    padding: 6px; }}
QMenu::item {{ padding: 7px 20px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p['PRIMARY_SOFT']}; }}
QSplitter::handle {{ background: transparent; width: 10px; }}
QSplitter::handle:hover {{ background: {p['PRIMARY_SOFT']}; }}
QToolTip {{ background: {p['SURFACE']}; color: {p['TEXT']}; border: 1px solid {p['BORDER']};
    padding: 5px 8px; }}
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


def _style_combo_views(widget: QWidget):
    """下拉弹层是独立窗口，必须直接给它设置样式，否则深色下会黑底黑字。"""
    p = P
    qss = (f"QListView {{ background-color:{p['SURFACE']}; color:{p['TEXT']};"
           f" border:1px solid {p['BORDER']}; outline:0; }}"
           f" QListView::item {{ background-color:{p['SURFACE']}; color:{p['TEXT']};"
           f" padding:6px 10px; min-height:20px; }}"
           f" QListView::item:selected {{ background-color:{p['PRIMARY_SOFT']};"
           f" color:{p['TEXT']}; }}")
    for combo in widget.findChildren(QComboBox):
        try:
            combo.view().setStyleSheet(qss)
            combo.view().window().setStyleSheet(qss)
            pal = combo.view().palette()
            pal.setColor(QPalette.Base, QColor(p['SURFACE']))
            pal.setColor(QPalette.Text, QColor(p['TEXT']))
            pal.setColor(QPalette.WindowText, QColor(p['TEXT']))
            pal.setColor(QPalette.ButtonText, QColor(p['TEXT']))
            pal.setColor(QPalette.Highlight, QColor(p['PRIMARY_SOFT']))
            pal.setColor(QPalette.HighlightedText, QColor(p['TEXT']))
            combo.view().setPalette(pal)
            combo.view().window().setPalette(pal)
            combo.view().setItemDelegate(_ComboDelegate(combo.view(), p))
        except Exception:  # noqa: BLE001
            pass


def title(label: QLabel):
    label.setProperty("role", "pageTitle")


def muted(label: QLabel):
    label.setProperty("role", "muted")


def card_title(label: QLabel):
    label.setProperty("role", "cardTitle")


def metric(label: QLabel):
    label.setProperty("role", "metric")


def _apply_palette():
    """原生控件和弹窗也跟随主题，不只依赖样式表。"""
    app = QApplication.instance()
    if app is None:
        return
    p = P
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(p["BG"]))
    pal.setColor(QPalette.WindowText, QColor(p["TEXT"]))
    pal.setColor(QPalette.Base, QColor(p["SURFACE"]))
    pal.setColor(QPalette.AlternateBase, QColor(p["ALT"]))
    pal.setColor(QPalette.Text, QColor(p["TEXT"]))
    pal.setColor(QPalette.Button, QColor(p["SURFACE"]))
    pal.setColor(QPalette.ButtonText, QColor(p["TEXT"]))
    pal.setColor(QPalette.Highlight, QColor(p["PRIMARY"]))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, QColor(p["SURFACE"]))
    pal.setColor(QPalette.ToolTipText, QColor(p["TEXT"]))
    pal.setColor(QPalette.PlaceholderText, QColor(p["MUTED"]))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        pal.setColor(QPalette.Disabled, role, QColor(p["MUTED"]))
    app.setPalette(pal)


def _refresh_label_roles(widget: QWidget):
    """把旧页面里写死的标题/说明颜色改成可跟随主题的属性样式。"""
    for label in widget.findChildren(QLabel):
        ss = label.styleSheet()
        if not ss:
            continue
        role = ""
        if "font-size:22px" in ss and "font-weight:700" in ss:
            role = "pageTitle"
        elif "font-size:24px" in ss and "font-weight:700" in ss:
            role = "metric"
        elif "font-weight:700" in ss and "font-size:14px" in ss:
            role = "cardTitle"
        elif "font-size:12px" in ss and "color:" in ss:
            role = "muted"
        if role:
            label.setProperty("role", role)
            label.setStyleSheet("")
            label.style().unpolish(label)
            label.style().polish(label)
            label.update()


def apply(widget: QWidget):
    apply_font()
    _apply_palette()
    widget.setStyleSheet(QSS)
    _refresh_label_roles(widget)
    _style_combo_views(widget)


def color(key: str) -> QColor:
    return QColor(P.get(key, "#000000"))


def set_variant(button, variant: str):
    button.setProperty("variant", variant)
    button.style().unpolish(button)
    button.style().polish(button)


set_mode("light")
