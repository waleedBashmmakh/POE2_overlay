"""What all windows of the overlay share: colours, letters, and the see-through window itself."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QWidget

import screen

GOLD, TEXT, DIM = QColor("#f0c36d"), QColor("#efe6d6"), QColor("#a99f8e")
WARN, PANEL, EDGE = QColor("#e58a5b"), QColor(14, 12, 11, 236), QColor(150, 118, 66)
SHORT = {"divine": "div", "exalted": "ex", "chaos": "c"}
TAGS = {"deadly": QColor("#ec6a5c"), "careful": QColor("#e8a75a"), "fine": DIM, "good": QColor("#8fc98a"),
        "take it": GOLD, "have it": QColor("#8fc98a"), "amulet only": QColor("#7fc4ff")}
FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)


def font(px, bold=False):
    f = QFont("Segoe UI")
    f.setPixelSize(max(9, round(px)))
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return f


class Glass(QWidget):
    """A see-through window that never takes focus and stays out of our own pictures."""

    def __init__(self, clickable, flags=FLAGS):
        super().__init__(None, flags if clickable else flags | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    def showEvent(self, e):
        screen.hide_from_capture(self.winId())
        super().showEvent(e)

    def place(self, x, y, w, h):
        self.setGeometry(round(x), round(y), round(w), round(h))
