"""The cheat sheet over the game, the card about a copied item, and the small button that opens the sheet.

The sheet leaves the game in front: clicks and the wheel work without taking the keyboard away. Only a
click into the search field (or Ctrl+Alt+F) takes it, and Esc gives it back.
"""
import re
from ctypes import wintypes

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFontMetricsF, QKeySequence, QPainter, QPen, QShortcut, QTextCharFormat, QTextLayout, QTextOption
from PySide6.QtWidgets import QAbstractScrollArea, QLineEdit, QSizeGrip, QWidget

from look import DIM, EDGE, FLAGS, GOLD, PANEL, TAGS, TEXT, WARN, Glass, font
from sheet import ITEM, Row

SOFT, LINE, OVER = QColor("#cdc3b2"), QColor(255, 255, 255, 14), QColor(240, 195, 109, 26)
BACK = QColor(17, 14, 12, 246)
STEP = 150      # rows laid out at a time; more follow while scrolling


def scale(height):
    """How large the reading windows are drawn: with the game, but never too small to read."""
    return min(max(height / 1600, .82), height / 900)


class Words:
    """A text that wraps, with parts in other colours."""

    def __init__(self, text, f, color, width, marks=(), right=False):
        self.lay = QTextLayout(text.replace("\n", "\u2028"), f)
        opt = QTextOption(Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft)
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.lay.setTextOption(opt)
        formats = []
        for at, long, c in ((0, len(text), color), *marks):
            r = QTextLayout.FormatRange()
            r.start, r.length = at, long
            r.format = QTextCharFormat()
            r.format.setForeground(c)
            formats.append(r)
        self.lay.setFormats(formats)
        self.lay.beginLayout()
        self.height = 0.0
        while (line := self.lay.createLine()).isValid():
            line.setLineWidth(max(20, width))
            line.setPosition(QPointF(0, self.height))
            self.height += line.height()
        self.lay.endLayout()

    def draw(self, p, x, y):
        self.lay.draw(p, QPointF(x, y))


class Rows(QAbstractScrollArea):
    """The list of a page. Paints only what is in view."""
    picked = Signal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self.s, self.rows, self.made, self.price, self.over, self.where = 0.9, [], [], lambda name, raw=False, times=1: None, None, False
        self.tall = 0.0
        self.setFrameShape(self.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.viewport().setMouseTracking(True)
        self.viewport().setAutoFillBackground(False)
        self.verticalScrollBar().valueChanged.connect(self._more_if_near)

    def set(self, rows, price, s, where=False, keep=False):
        """price: name -> text or None. where: say on which page each row is. keep: stay at this place."""
        at, many = self.verticalScrollBar().value(), len(self.made)
        self.rows, self.price, self.s, self.where = rows, price, s, where
        self.made, self.tall, self.over = [], 0.0, None
        self._make(max(STEP, many if keep else 0))
        self.verticalScrollBar().setValue(at if keep else 0)
        self.viewport().update()

    def _rich(self, text):
        """The text with its {items} replaced by name and price, and where those are."""
        text = text.replace(")%", ")\u2060%")       # never break a line there
        names = ITEM.findall(text)
        if len(names) > 2 and not ITEM.sub("", text).replace(",", "").replace(" ", ""):      # a list of drops: the dearest first
            text = ", ".join("{" + n + "}" for n in sorted(names, key=lambda n: -(self.price(n, True) or 0)))
        out, marks, last = "", [], 0
        for m in ITEM.finditer(text):
            out += text[last:m.start()]
            marks.append((len(out), len(m[1]), TEXT))
            out += m[1]
            cost = self.price(m[1])
            if cost:
                marks.append((len(out) + 1, len(cost), GOLD))
                out += "\u00a0" + cost.replace(" ", "\u00a0")
            last = m.end()
        return out + text[last:], marks

    def _make(self, count):
        s, wide = self.s, self.viewport().width()
        pad, y = 22 * s, self.tall
        for r in self.rows[len(self.made):len(self.made) + count]:
            if r.head:
                w = Words(r.title, font(17 * s, True), GOLD, wide - 2 * pad)
                y += (20 if self.made else 6) * s
                self.made.append((y, w.height + 10 * s, r, [(pad, 2 * s, w)]))
                y += w.height + 10 * s
                continue
            parts, right = [], 0.0
            cost = self.price(r.item, times=r.times) if r.item else None
            value = " · ".join(x for x in (r.value if r.value != "copy" else "", cost) if x)
            if value or r.tag or r.go or r.copy:
                shown = value or r.tag or ("copy" if r.copy else "›")
                color = GOLD if cost else TAGS.get(r.tag, DIM) if not value else SOFT
                f = font(15 * s, bool(cost))
                right = min(wide * .3, QFontMetricsF(f).horizontalAdvance(shown) + 6)
                parts.append((wide - pad - right, 0, Words(shown, f, color, right, right=True)))
                right += 16 * s
            room = wide - 2 * pad - right
            text, marks = self._rich(r.text)
            title, tmarks = self._rich(r.title)
            f = font(15 * s, True)
            left = 0.0
            if title:
                long = QFontMetricsF(f).horizontalAdvance(title)
                left = room if not text else min((wide - 2 * pad) * .33, 330 * s)
                parts.append((pad, 0, Words(title, f, TEXT, left - 14 * s if text else room, tmarks)))
                if self.where:
                    sub = self.where(r)
                    if sub:
                        parts.append((pad, parts[-1][2].height + 1, Words(sub, font(12 * s), DIM, max(left - 14 * s, 60))))
            if text:
                parts.append((pad + left, 0, Words(text, font(15 * s), SOFT, room - left, marks)))
            tall = max((dy + w.height for _, dy, w in parts), default=0) + 13 * s
            self.made.append((y, tall, r, [(x, dy + 6.5 * s, w) for x, dy, w in parts]))
            y += tall
        self.tall = y
        self._bar()

    def _bar(self):
        b = self.verticalScrollBar()
        more = (len(self.rows) - len(self.made)) * 40 * self.s
        b.setPageStep(self.viewport().height())
        b.setSingleStep(round(46 * self.s))
        b.setRange(0, max(0, round(self.tall + more + 24 * self.s - self.viewport().height())))

    def _more_if_near(self, at):
        while len(self.made) < len(self.rows) and at + self.viewport().height() * 1.5 > self.tall:
            self._make(STEP)
        self.over = None
        self.viewport().update()

    def show_row(self, row):
        """Scrolls to a row and marks it for a moment."""
        while row not in [m[2] for m in self.made] and len(self.made) < len(self.rows):
            self._make(STEP)
        at = next((m for m in self.made if m[2] is row), None)
        if at:
            self.verticalScrollBar().setValue(round(at[0] - 60 * self.s))
            self.over = at
            self.viewport().update()

    def resizeEvent(self, _):
        self.set(self.rows, self.price, self.s, self.where, True)

    def paintEvent(self, _):
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s, top, h, wide = self.s, self.verticalScrollBar().value(), self.viewport().height(), self.viewport().width()
        for m in self.made:
            y, tall, r, parts = m
            if y + tall < top or y > top + h:
                continue
            y -= top
            if m is self.over and not r.head:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(OVER)
                p.drawRoundedRect(QRectF(10 * s, y, wide - 20 * s, tall), 5 * s, 5 * s)
            for x, dy, w in parts:
                w.draw(p, x, y + dy)
            if not r.head:
                p.setPen(QPen(LINE, 1))
                p.drawLine(QPointF(22 * s, y + tall), QPointF(wide - 22 * s, y + tall))

    def _at(self, pos):
        y = pos.y() + self.verticalScrollBar().value()
        return next((m for m in self.made if m[0] <= y < m[0] + m[1]), None)

    def mouseMoveEvent(self, e):
        m = self._at(e.position())
        can = bool(m and (m[2].go or m[2].copy or m[2].mark or self.where))
        m = m if can else None
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if can else Qt.CursorShape.ArrowCursor)
        if m is not self.over:
            self.over = m
            self.viewport().update()

    def leaveEvent(self, _):
        self.over = None
        self.viewport().update()

    def mousePressEvent(self, e):
        m = self._at(e.position())
        if m and e.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(m[2])


class Contents(QWidget):
    """The list on the left: the groups, and the pages of the open one."""
    picked = Signal(str)

    def __init__(self, parent, sheet):
        super().__init__(parent)
        self.sheet, self.s, self.now, self.open, self.zones, self.over = sheet, 0.9, "start", "Now", [], None
        self.groups = {}
        for i in sheet.order:
            p = sheet.pages[i]
            if not p.quiet:
                self.groups.setdefault(p.group, []).append(p)
        self.setMouseTracking(True)

    def show_page(self, page):
        self.now, self.open = page.id, page.group
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s, y, wide = self.s, 6 * self.s, self.width()
        self.zones = []
        for group, pages in self.groups.items():
            box = QRectF(8 * s, y, wide - 12 * s, 36 * s)
            on = group == self.open
            self._line(p, box, group, font(16 * s, True), GOLD if on else TEXT, ("group", group), 10)
            p.setPen(DIM)
            p.setFont(font(13 * s))
            p.drawText(box.adjusted(0, 0, -10 * s, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "" if on else str(len(pages)))
            y += 37 * s
            if on:
                for page in pages:
                    here = page.id == self.now or self.now.startswith("pool:") and page.id == "pools"
                    box = QRectF(8 * s, y, wide - 12 * s, 29 * s)
                    if here:
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(QColor(92, 68, 28, 190))
                        p.drawRoundedRect(box, 5 * s, 5 * s)
                    self._line(p, box, page.title, font(15 * s, here), QColor("#fff1cf") if here else SOFT, ("page", page.id), 20)
                    y += 30 * s
                y += 6 * s

    def _line(self, p, box, text, f, color, key, left):
        s = self.s
        if key == self.over:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(OVER)
            p.drawRoundedRect(box, 5 * s, 5 * s)
        self.zones.append((box, key))
        p.setFont(f)
        p.setPen(color)
        inner = box.adjusted(left * s, 0, -8 * s, 0)
        p.drawText(inner, Qt.AlignmentFlag.AlignVCenter, QFontMetricsF(f).elidedText(text, Qt.TextElideMode.ElideRight, inner.width()))

    def _key(self, pos):
        return next((k for box, k in self.zones if box.contains(pos)), None)

    def mouseMoveEvent(self, e):
        k = self._key(e.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if k else Qt.CursorShape.ArrowCursor)
        if k != self.over:
            self.over = k
            self.update()

    def leaveEvent(self, _):
        self.over = None
        self.update()

    def mousePressEvent(self, e):
        k = self._key(e.position())
        if k and k[0] == "page":
            self.picked.emit(k[1])
        elif k:
            self.picked.emit(self.groups[k[1]][0].id)


class SheetWindow(Glass):
    """The whole sheet: search on top, contents on the left, the page on the right."""
    SIZE = (1120, 820)
    closed = Signal()
    copied = Signal(str)
    marked = Signal(str)
    moved = Signal(object)
    left = Signal()             # another window is in front now

    def __init__(self, sheet):
        super().__init__(True, FLAGS & ~Qt.WindowType.WindowDoesNotAcceptFocus)
        self.sheet, self.s = sheet, 0.9
        self.page, self.back = sheet.pages["start"], []
        self.live = lambda page: None           # rows of the pages that change with the moment
        self.extra = lambda: ()                 # more rows for the search, such as uniques
        self.price = lambda name, raw=False, times=1: None
        self.foot, self.foot_warn, self.say = "", False, ""
        self.drag = None
        self.contents, self.rows = Contents(self, sheet), Rows(self)
        self.find = QLineEdit(self)
        self.find.setPlaceholderText("Search everything: an item, a boss, a modifier, a word …")
        self.find.textChanged.connect(lambda _: self.typing.start())
        self.find.returnPressed.connect(self._first)
        self.typing = QTimer(self, singleShot=True, interval=70)
        self.typing.timeout.connect(self.fill)
        self.hush = QTimer(self, singleShot=True, interval=2200)
        self.hush.timeout.connect(self._quiet)
        self.grip = QSizeGrip(self)
        self.contents.picked.connect(self.go)
        self.rows.picked.connect(self._pick)
        QShortcut(QKeySequence("Esc"), self, self._escape)
        QShortcut(QKeySequence("Ctrl+F"), self, self.type)
        QShortcut(QKeySequence("Alt+Left"), self, self.go_back)
        self.setMouseTracking(True)
        self.setMinimumSize(QSize(560, 380))

    # ---------- what is shown ----------
    def style(self, s):
        self.s = s
        for w in (self.contents, self.rows):
            w.s = s
        self.find.setFont(font(17 * s))
        self.find.setStyleSheet(f"QLineEdit {{ background: #1f1a15; color: {TEXT.name()}; border: 1px solid #504430; border-radius: {round(6 * s)}px;"
                                f" padding: 0 {round(10 * s)}px; selection-background-color: #7a5a22; }} QLineEdit:focus {{ border-color: {GOLD.name()}; }}")
        self.rows.setStyleSheet(f"QAbstractScrollArea {{ background: transparent; }} QScrollBar:vertical {{ background: transparent; width: {round(12 * s)}px; margin: 2px; }}"
                                f" QScrollBar::handle:vertical {{ background: #5a4a30; border-radius: {round(4 * s)}px; min-height: 40px; }}"
                                " QScrollBar::handle:vertical:hover { background: #8a7040; } QScrollBar::add-line, QScrollBar::sub-line { height: 0; }"
                                " QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }")

    def go(self, name, row=None, remember=True):
        page = self.sheet.page(name)
        if remember and page is not self.page:
            self.back = (self.back + [self.page.id])[-30:]
        self.page = page
        self.find.blockSignals(True)
        self.find.clear()
        self.find.blockSignals(False)
        self.fill()
        if row:
            self.rows.show_row(row)

    def go_back(self):
        if self.find.text():
            self.find.clear()
        elif self.back:
            self.go(self.back.pop(), remember=False)

    def fill(self, keep=False):
        """Lays the page out anew; with keep the place in it stays."""
        words = self.find.text().strip()
        if len(words) > 1:
            found = self.sheet.search(words, self.extra())
            self.rows.set(found or [Row("Nothing found", "Try fewer or shorter words.")], self.price, self.s, self._where if found else False, keep)
        else:
            rows = self.live(self.page)
            rows = self.page.rows if rows is None else rows
            if self.page.id in ("omens", "essences", "shapes", "gems", "ritual", "forgemarks", "runes", "temple", "breach", "delirium", "expedition"):
                rows = self._by_price(rows)
            self.rows.set(rows, self.price, self.s, False, keep)
        self.contents.show_page(self.page)
        self.update()

    def _by_price(self, rows):
        """Sorts the items under each heading, the dearest first; other rows stay where they are."""
        out, part = [], []

        def flush():        # those without a price last, in the order they had
            out.extend(sorted(part, key=lambda r: -(self.price(r.item, True, r.times) or 0)))
            part.clear()
        for r in rows:
            if r.head or not r.item:
                flush()
                out.append(r)
            else:
                part.append(r)
        flush()
        return out

    def _where(self, r):
        p = self.sheet.pages.get(r.page)
        return (p.title + (f" › {r.under.split(' · ')[0]}" if r.under else "")) if p else r.under

    def _pick(self, r):
        if r.copy:
            self.copied.emit(r.copy)
            self.tell("Copied")
        elif r.mark and not self.find.text():
            self.marked.emit(r.mark)
        elif r.go:
            self.go(r.go)
        elif self.find.text() and r.page:
            row = r if any(x is r for x in self.sheet.pages[r.page].rows) else None
            self.go(r.page, row)

    def _first(self):
        r = next((r for r in self.rows.rows if r.page or r.go), None)
        if r:
            self._pick(r)

    def tell(self, text):
        self.say = text
        self.hush.start()
        self.update()

    def _quiet(self):
        self.say = ""
        self.update()

    # ---------- the window ----------
    def type(self):
        self.activateWindow()
        self.raise_()
        self.find.setFocus()
        self.find.selectAll()

    def _escape(self):
        if self.find.text():
            self.find.clear()
        else:
            self.close()

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)

    def changeEvent(self, e):
        if e.type() == QEvent.Type.ActivationChange and not self.isActiveWindow():
            self.left.emit()
        super().changeEvent(e)

    def nativeEvent(self, kind, message):
        # a click must not take the keyboard from the game, unless it goes into the search field
        if kind == b"windows_generic_MSG" and wintypes.MSG.from_address(int(message)).message == 0x0021:
            if not self.isActiveWindow() and not self.find.geometry().contains(self.mapFromGlobal(QCursor.pos())):
                return True, 3
        return False, 0

    def resizeEvent(self, _):
        s, w, h = self.s, self.width(), self.height()
        side = round(224 * s)
        self.find.setGeometry(side + round(14 * s), round(12 * s), w - side - round(76 * s), round(38 * s))
        self.contents.setGeometry(0, round(60 * s), side, h - round(94 * s))
        self.rows.setGeometry(side + 1, round(118 * s), w - side - round(6 * s), h - round(152 * s))
        self.grip.setGeometry(w - 18, h - 18, 16, 16)

    def _zones(self):
        s, w = self.s, self.width()
        return {"close": QRectF(w - 50 * s, 12 * s, 38 * s, 38 * s), "back": QRectF(w - 98 * s, 66 * s, 86 * s, 30 * s)}

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s, w, h, side = self.s, self.width(), self.height(), 224 * self.s
        p.setPen(QPen(EDGE, 1))
        p.setBrush(BACK)
        p.drawRoundedRect(QRectF(.5, .5, w - 1, h - 1), 9 * s, 9 * s)
        p.setPen(QPen(LINE, 1))
        p.drawLine(QPointF(side, 60 * s), QPointF(side, h - 34 * s))
        p.drawLine(QPointF(8 * s, 60 * s), QPointF(w - 8 * s, 60 * s))
        p.drawLine(QPointF(8 * s, h - 34 * s), QPointF(w - 8 * s, h - 34 * s))

        def text(x, y, wide, tall, t, f, c, side=Qt.AlignmentFlag.AlignLeft):
            p.setFont(f)
            p.setPen(c)
            p.drawText(QRectF(x, y, wide, tall), side | Qt.AlignmentFlag.AlignVCenter, QFontMetricsF(f).elidedText(t, Qt.TextElideMode.ElideRight, wide))
        text(20 * s, 12 * s, side - 24 * s, 38 * s, "Cheat sheet", font(20 * s, True), GOLD)
        words = self.find.text().strip()
        title = "Search" if len(words) > 1 else self.page.title
        about = f"{len(self.rows.rows)} found, the best first. Click one to open its page." if len(words) > 1 else self.page.about
        text(side + 22 * s, 66 * s, w - side - 140 * s, 28 * s, title, font(22 * s, True), TEXT)
        text(side + 22 * s, 93 * s, w - side - 44 * s, 20 * s, about, font(14 * s), DIM)
        z = self._zones()
        text(z["close"].x(), z["close"].y(), z["close"].width(), z["close"].height(), "✕", font(18 * s), SOFT, Qt.AlignmentFlag.AlignHCenter)
        if self.back or words:
            text(z["back"].x(), z["back"].y(), z["back"].width() - 8 * s, z["back"].height(), "‹ Back", font(15 * s), GOLD, Qt.AlignmentFlag.AlignRight)
        text(20 * s, h - 34 * s, w - 60 * s, 34 * s, self.say or self.foot, font(13 * s), GOLD if self.say else WARN if self.foot_warn else DIM)

    def mousePressEvent(self, e):
        z, at = self._zones(), e.position()
        if e.button() == Qt.MouseButton.BackButton or z["back"].contains(at) and (self.back or self.find.text()):
            self.go_back()
        elif z["close"].contains(at):
            self.close()
        elif at.y() < 116 * self.s or at.y() > self.height() - 34 * self.s:
            self.drag = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        z, at = self._zones(), e.position()
        self.setCursor(Qt.CursorShape.PointingHandCursor if z["close"].contains(at) or z["back"].contains(at) and self.back else Qt.CursorShape.ArrowCursor)
        if self.drag is not None:
            self.move(e.globalPosition().toPoint() - self.drag)

    def mouseReleaseEvent(self, _):
        if self.drag is not None:
            self.drag = None
            self.moved.emit(self.geometry())


class SheetButton(Glass):
    """A small tab at the left edge of the game that opens the sheet."""
    pressed = Signal()
    WIDE, TALL = 26, 56

    def __init__(self):
        super().__init__(True)
        self.over = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, _):
        self.over = True
        self.update()

    def leaveEvent(self, _):
        self.over = False
        self.update()

    def mousePressEvent(self, _):
        self.pressed.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(1 if self.over else .55)
        w, h = self.width(), self.height()
        p.setPen(QPen(GOLD if self.over else EDGE, 1))
        p.setBrush(QColor(60, 44, 20, 240) if self.over else PANEL)
        p.drawRoundedRect(QRectF(-w * .5, .5, w * 1.5 - 1, h - 1), w * .3, w * .3)
        p.setFont(font(h * .42, True))
        p.setPen(GOLD)
        p.drawText(QRectF(0, 0, w * .96, h), Qt.AlignmentFlag.AlignCenter, "?")


class Notice(Glass):
    """One or two lines about the area just entered. Goes away by itself."""

    def __init__(self):
        super().__init__(False)
        self.title, self.text, self.s = "", "", 0.9
        self.gone = QTimer(self, singleShot=True, interval=9000)
        self.gone.timeout.connect(self.hide)

    def tell(self, title, text, s):
        self.title, self.text, self.s = title, text, s
        self.gone.start()
        self.update()
        return max(QFontMetricsF(font(18 * s, True)).horizontalAdvance(title), QFontMetricsF(font(15 * s)).horizontalAdvance(text)) + 40 * s, 58 * s

    def paintEvent(self, _):
        p, s, w, h = QPainter(self), self.s, self.width(), self.height()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(EDGE, 1))
        p.setBrush(PANEL)
        p.drawRoundedRect(QRectF(.5, .5, w - 1, h - 1), 7 * s, 7 * s)
        for y, tall, t, f, c in ((5, 26, self.title, font(18 * s, True), GOLD), (30, 22, self.text, font(15 * s), TEXT)):
            p.setFont(f)
            p.setPen(c)
            p.drawText(QRectF(0, y * s, w, tall * s), Qt.AlignmentFlag.AlignCenter, t)


class ItemCard(Glass):
    """What Ctrl+C on an item tells: price, tiers, danger. Two buttons at the bottom."""
    WIDE = 440
    asked = Signal(str)         # "trade", "sheet" or "close"
    STAY = 12000

    def __init__(self):
        super().__init__(True)
        self.s, self.head, self.lines, self.buttons, self.zones, self.over = 0.9, ("", "", "", None), [], [], [], None
        self.setMouseTracking(True)
        self.gone = QTimer(self, singleShot=True, interval=self.STAY)
        self.gone.timeout.connect(self._leave)

    def set(self, head, lines, buttons, s):
        """head: (title, below it, big text, its colour); lines: [(text, note, tag, how full 0-1 or -1, small word)].
        Returns how high the card has to be."""
        self.head, self.lines, self.buttons, self.s = head, lines, buttons, s
        self.gone.start()
        self.update()
        return self.lay(None)

    def _leave(self):
        if self.underMouse():
            self.gone.start()
        else:
            self.hide()

    def lay(self, p):
        s, pad, wide = self.s, 18 * self.s, self.WIDE * self.s
        y, room = 12 * s, wide - 2 * pad
        title, below, big, color = self.head

        def put(text, f, c, x=pad, w=room, gap=2, marks=()):
            nonlocal y
            t = Words(text, f, c, w, marks)
            if p:
                t.draw(p, x, y)
            y += t.height + gap * s
        put(title, font(19 * s, True), GOLD, w=room - 26 * s)
        if below:
            put(below, font(14 * s), DIM)
        if big:
            y += 3 * s
            put(big, font(22 * s, True), color or TEXT, gap=4)
        if self.lines:
            y += 5 * s
            if p:
                p.setPen(QPen(LINE, 1))
                p.drawLine(QPointF(pad, y), QPointF(wide - pad, y))
            y += 6 * s
        for text, note, tag, full, word in self.lines:
            c = TAGS.get(tag, TEXT)
            f = font(13 * s, True)
            off = QFontMetricsF(f).horizontalAdvance(word) + 12 * s if word else 0
            top = y
            put(text, font(15 * s), TEXT if tag in ("", "fine") else c, w=room - off, gap=0)
            if p and word:
                p.setFont(f)
                p.setPen(c if tag else DIM)
                p.drawText(QRectF(pad, top, room, 20 * s), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, word)
            if full >= 0:
                if p:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(255, 255, 255, 22))
                    p.drawRoundedRect(QRectF(pad, y + 2 * s, room, 3 * s), 1.5 * s, 1.5 * s)
                    p.setBrush(c if tag else GOLD)
                    p.drawRoundedRect(QRectF(pad, y + 2 * s, max(3 * s, room * full), 3 * s), 1.5 * s, 1.5 * s)
                y += 7 * s
            if note:
                put(note, font(13 * s), DIM, gap=0)
            y += 7 * s
        if self.buttons:
            y += 3 * s
            each = (room - (len(self.buttons) - 1) * 8 * s) / len(self.buttons)
            zones = []
            for i, (label, key) in enumerate(self.buttons):
                box = QRectF(pad + i * (each + 8 * s), y, each, 32 * s)
                zones.append((box, key))
                if p:
                    p.setPen(QPen(GOLD if key == self.over else QColor("#504430"), 1))
                    p.setBrush(QColor(92, 68, 28) if key == self.over else QColor(28, 24, 20))
                    p.drawRoundedRect(box, 5 * s, 5 * s)
                    p.setFont(font(14 * s))
                    p.setPen(TEXT)
                    p.drawText(box, Qt.AlignmentFlag.AlignCenter, label)
            self.zones = zones
            y += 36 * s
        else:
            self.zones = []
        self.zones = [*self.zones, (QRectF(wide - 38 * s, 8 * s, 30 * s, 30 * s), "close")]
        return y + 10 * s

    def paintEvent(self, _):
        p, s = QPainter(self), self.s
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(EDGE, 1))
        p.setBrush(BACK)
        p.drawRoundedRect(QRectF(.5, .5, self.width() - 1, self.height() - 1), 8 * s, 8 * s)
        p.setFont(font(15 * s))
        p.setPen(GOLD if self.over == "close" else DIM)
        p.drawText(QRectF(self.WIDE * s - 38 * s, 8 * s, 30 * s, 30 * s), Qt.AlignmentFlag.AlignCenter, "✕")
        self.lay(p)

    def _key(self, pos):
        return next((k for box, k in self.zones if box.contains(pos)), None)

    def mouseMoveEvent(self, e):
        k = self._key(e.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if k else Qt.CursorShape.ArrowCursor)
        if k != self.over:
            self.over = k
            self.update()

    def leaveEvent(self, _):
        self.over = None
        self.update()

    def mousePressEvent(self, e):
        k = self._key(e.position())
        if k:
            self.asked.emit(k)
