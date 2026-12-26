"""The stash tracker window: total, gain of this session, a chart, and what changed."""
import time

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QHBoxLayout, QHeaderView, QLabel, QMainWindow,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import prices
import reader

GOLD, TEXT, DIM, UP, DOWN = "#f0c36d", "#efe6d6", "#a99f8e", "#8fc98a", "#e58a5b"
SHORT = {"divine": "div", "exalted": "ex", "chaos": "c"}
RANGES = (("Session", None), ("24 hours", 86400), ("7 days", 7 * 86400), ("All", 0))
STYLE = f"""
QWidget {{ background: #14110f; color: {TEXT}; font-family: 'Segoe UI'; font-size: 14px; }}
QLabel#dim {{ color: {DIM}; }}
QPushButton {{ background: #1c1814; border: 1px solid #504430; border-radius: 4px; padding: 5px 12px; }}
QPushButton:hover {{ border-color: {GOLD}; }}
QPushButton:checked {{ background: #5c441c; border-color: {GOLD}; color: #fff1cf; }}
QTableWidget {{ border: 1px solid #3a3124; gridline-color: transparent; background: #181411; }}
QTableWidget::item {{ padding: 3px 8px; }}
QHeaderView::section {{ background: #1c1814; color: {DIM}; border: 0; padding: 5px 8px; }}
"""


def signed(v):
    return "0" if not v else ("+" if v > 0 else "−") + prices.show(abs(v))


def ago(then, now):
    m = int((now - then) / 60)
    return "now" if m < 1 else f"{m} min ago" if m < 60 else f"{m // 60} h ago" if m < 2880 else f"{m // 1440} days ago"


class Chart(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(200)
        self.setMouseTracking(True)
        self.points, self.unit, self.at = [], "divine", None

    def set(self, points, unit):
        self.points, self.unit = points, unit
        self.update()

    def mouseMoveEvent(self, e):
        self.at = e.position().x()
        self.update()

    def leaveEvent(self, _):
        self.at = None
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        small = QFont("Segoe UI")
        small.setPixelSize(12)
        p.setFont(small)
        w, h, pts = self.width(), self.height(), self.points
        p.setPen(QColor(DIM))
        if len(pts) < 2 or pts[-1][0] <= pts[0][0]:
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "The line starts after the first change in your stash")
            return
        low, high = min(v for _, v in pts), max(v for _, v in pts)
        room = max((high - low) * 0.1, high * 0.02, 0.0001)
        low, high = max(0, low - room), high + room
        box = QRectF(58, 10, w - 72, h - 38)
        t0, t1 = pts[0][0], pts[-1][0]

        def spot(t, v):
            return QPointF(box.left() + (t - t0) / (t1 - t0) * box.width(), box.bottom() - (v - low) / (high - low) * box.height())

        for i in range(4):
            v = low + (high - low) * i / 3
            y = spot(t0, v).y()
            p.setPen(QPen(QColor("#2b241b"), 1))
            p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
            p.setPen(QColor(DIM))
            p.drawText(QRectF(0, y - 9, 50, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, prices.show(v))
        form = "%H:%M" if t1 - t0 < 86400 * 1.2 else "%d %b"
        for i in range(4):
            t = t0 + (t1 - t0) * i / 3
            x = spot(t, low).x()
            side = (Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignHCenter, Qt.AlignmentFlag.AlignHCenter, Qt.AlignmentFlag.AlignRight)[i]
            p.drawText(QRectF(x - (0 if i == 0 else 100 if i == 3 else 50), box.bottom() + 6, 100, 18), side, time.strftime(form, time.localtime(t)))
        # the amount stays the same until the next change, so the line goes in steps
        path = QPainterPath(spot(*pts[0]))
        for a, b in zip(pts, pts[1:]):
            path.lineTo(spot(b[0], a[1]))
            path.lineTo(spot(*b))
        area = QPainterPath(path)
        area.lineTo(box.bottomRight())
        area.lineTo(box.bottomLeft())
        p.fillPath(area, QBrush(QColor(240, 195, 109, 28)))
        p.setPen(QPen(QColor(GOLD), 2))
        p.drawPath(path)
        if self.at is not None and box.left() <= self.at <= box.right():
            t = t0 + (self.at - box.left()) / box.width() * (t1 - t0)
            v = [v for when, v in pts if when <= t][-1]
            c = spot(t, v)
            p.setPen(QPen(QColor(DIM), 1, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(c.x(), box.top()), QPointF(c.x(), box.bottom()))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(GOLD))
            p.drawEllipse(c, 4, 4)
            text = f"{prices.show(v)} {SHORT[self.unit]} · {time.strftime('%d %b %H:%M', time.localtime(t))}"
            wide = QFontMetricsF(small).horizontalAdvance(text) + 16
            tip = QRectF(min(max(c.x() - wide / 2, box.left()), box.right() - wide), box.top(), wide, 22)
            p.setBrush(QColor("#2a2016"))
            p.drawRoundedRect(tip, 4, 4)
            p.setPen(QColor(TEXT))
            p.drawText(tip, Qt.AlignmentFlag.AlignCenter, text)


def table(*heads):
    t = QTableWidget(0, len(heads))
    t.setHorizontalHeaderLabels(heads)
    t.verticalHeader().hide()
    t.setShowGrid(False)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
    t.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    head = t.horizontalHeader()
    head.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    head.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    for i in range(len(heads)):
        t.horizontalHeaderItem(i).setTextAlignment(Qt.AlignmentFlag.AlignVCenter | (Qt.AlignmentFlag.AlignRight if i else Qt.AlignmentFlag.AlignLeft))
    return t


def fill(t, rows):
    """rows: lists of (text, colour)."""
    t.setRowCount(len(rows))
    for y, row in enumerate(rows):
        for x, (text, color) in enumerate(row):
            cell = QTableWidgetItem(text)
            cell.setForeground(QColor(color))
            cell.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | (Qt.AlignmentFlag.AlignRight if x else Qt.AlignmentFlag.AlignLeft))
            t.setItem(y, x, cell)


class TrackerWindow(QMainWindow):
    closed = Signal()
    unit_picked = Signal(str)

    def __init__(self, tracker):
        super().__init__()
        self.tracker, self.league, self.unit, self.span = tracker, None, "divine", None
        self.listing = "all"
        self.setWindowTitle("Stash tracker")
        self.setStyleSheet(STYLE)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)     # the game stays in front
        root = QWidget()
        self.setCentralWidget(root)
        page = QVBoxLayout(root)
        page.setContentsMargins(18, 14, 18, 14)
        page.setSpacing(12)

        top = QHBoxLayout()
        self.total, self.gain, self.note = QLabel(), QLabel(), QLabel(objectName="dim")
        for lab in (self.total, self.gain):
            lab.setTextFormat(Qt.TextFormat.RichText)
            top.addWidget(lab)
            top.addSpacing(26)
        top.addStretch()
        self.units = self._choice(top, [(u.capitalize(), u) for u in prices.UNITS], self.unit_picked.emit)
        page.addLayout(top)

        mid = QHBoxLayout()
        self.ranges = self._choice(mid, RANGES, self._range)
        self.ranges[0][1].setChecked(True)
        self.moved = QLabel(objectName="dim")
        mid.addSpacing(10)
        mid.addWidget(self.moved)
        mid.addStretch()
        for text, fn in (("New session", self._new), ("Clear history…", self._clear)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            mid.addWidget(b)
        page.addLayout(mid)
        self.chart = Chart()
        page.addWidget(self.chart, 3)
        pick = QHBoxLayout()
        self.lists = self._choice(pick, (("All items", "all"), ("Changed this session", "changed")), self._list)
        self.lists[0][1].setChecked(True)
        pick.addStretch()
        low = QHBoxLayout()
        low.setSpacing(12)
        self.tabs = table("Tab", "Worth", "Last seen")
        self.all, self.items = table("Item", "Amount", "Worth", "Tab"), table("Item", "Amount", "Worth")
        self.items.hide()
        right = QVBoxLayout()
        right.addLayout(pick)
        right.addWidget(self.all)
        right.addWidget(self.items)
        low.addWidget(self.tabs, 2)
        low.addLayout(right, 3)
        page.addLayout(low, 4)
        self.note.setWordWrap(True)
        page.addWidget(self.note)

    def _choice(self, row, options, picked):
        group, made = QButtonGroup(self), []
        for text, key in options:
            b = QPushButton(text)
            b.setCheckable(True)
            b.clicked.connect(lambda _=0, k=key: picked(k))
            group.addButton(b)
            row.addWidget(b)
            made.append((key, b))
        return made

    def _range(self, span):
        self.span = span
        self.show_now(self.league, self.unit)

    def _list(self, which):
        self.listing = which
        self.all.setVisible(which == "all")
        self.items.setVisible(which == "changed")

    def _new(self):
        self.tracker.new_session(self.league)
        self.show_now(self.league, self.unit)

    def _clear(self):
        if QMessageBox.question(self, "Clear history", f"Delete the whole stash history of {self.league}? This can't be undone.") \
                == QMessageBox.StandardButton.Yes:
            self.tracker.clear(self.league)
            self.show_now(self.league, self.unit)

    def show_now(self, league, unit):
        self.league, self.unit = league, unit
        tr, now = self.tracker, time.time()
        d = tr.league(league)
        ready = bool(tr.rates) and tr.price_league == league
        rate, short = (tr.rates[unit] if ready else 0), SHORT[unit]
        for key, b in self.units:
            b.setChecked(key == unit)

        def big(title, text, color):
            return (f"<span style='color:{DIM};font-size:13px'>{title}</span><br>"
                    f"<span style='color:{color};font-size:28px;font-weight:600'>{text}</span> <span style='color:{DIM}'>{short}</span>")

        total, gain = tr.total(league) * rate, tr.gain(league) * rate
        self.total.setText(big("All tracked tabs", prices.show(total) if ready else "–", GOLD))
        since = time.strftime("%d %b %H:%M", time.localtime(d["since"])) if d["since"] else ""
        self.gain.setText(big(f"This session{', since ' + since if since else ''}", signed(gain) if ready else "–",
                              UP if gain > 0 else DOWN if gain < 0 else TEXT))
        start = (d["since"] or 0) if self.span is None else now - self.span if self.span else 0
        line = tr.line(league, unit, start)
        if line and ready:
            line = line + [(now, total)]
        self.chart.set(line, unit)
        moved = line[-1][1] - line[0][1] if line else 0
        if abs(moved) < total / 5000:       # rounding, not a change
            moved = 0
        self.moved.setText(f"{signed(moved)} {short} in this view, price changes included" if len(line) > 1 else "")
        fill(self.tabs, [[(tab, TEXT), (prices.show(v * rate) if ready else "–", GOLD), (ago(when, now), DIM)]
                         for tab, v, when in tr.tabs(league)])
        fill(self.all, [[(n, TEXT), (str(c), TEXT),
                         (prices.show(v * rate) if v is not None and ready else "no price", DIM if v is None else GOLD),
                         (", ".join(tabs), DIM)] for n, c, v, tabs in tr.everything(league)])
        fill(self.items, [[(n, TEXT), (f"{c:+d}".replace("-", "−"), UP if c > 0 else DOWN),
                           (signed(v * rate) if v is not None and ready else "no price", DIM if v is None else UP if v > 0 else DOWN)]
                          for n, c, v in tr.changes(league)])
        left = [lay["tab"] for lay in reader.LAYOUTS if lay["tab"] not in d["tabs"]]
        self.note.setText(f"{league} · a tab updates when you open it in the game"
                          + (f"\nNot counted yet, open the ones you have: {', '.join(left)}" if left else ""))

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)
