"""PoE2 Stash Overlay: live currency values on the stash, and temple proposals on the console.

Start it with Start.cmd (or: pythonw overlay.py). It sits in the tray and shows itself only
while Path of Exile 2 is the active window.
"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")     # work in real screen pixels

from PySide6.QtCore import (QAbstractNativeEventFilter, QBuffer, QIODevice, QLockFile, QObject, QPointF,
                            QRectF, Qt, QTimer, QUrl, Signal)
from PySide6.QtGui import (QAction, QActionGroup, QColor, QCursor, QDesktopServices, QFont, QFontMetricsF, QIcon, QImage,
                           QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon, QWidget

import crystals
import history
import itemcheck
import mapreader
import prices
import reader
import screen
import sheet
import sheet_view
import tracker
import uniques
import update
from look import DIM, EDGE, GOLD, PANEL, SHORT, TAGS, TEXT, WARN, Glass, font
from watcher import Watcher

HERE = Path(__file__).parent
STORE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "poe2-stash-overlay"
UNIT_COLOR = {"divine": QColor("#f0d9a0"), "exalted": QColor("#e8bd62"), "chaos": QColor("#d9c08a")}


def valued(state, book, unit):
    """Turns what was read into numbers: per slot (name, count, each, stack), total, problems."""
    rows, total, unknown = {}, 0.0, 0
    for i, (name, count) in state["items"].items():
        each = book.price(name, unit) if book and name else None
        stack = each * count if each is not None and count is not None else None
        rows[i] = (name, count, each, stack)
        if stack is None:
            unknown += 1
        else:
            total += stack
    return rows, total, unknown


def not_owned(state, book, unit):
    """The empty slots in view that belong to one item: {slot: what one costs, as text}."""
    found = {}
    for i, sl in enumerate(state["slots"]):
        if sl["name"] and not sl.get("opt") and sl["w"] == sl["h"] and i not in state["items"] and state["clear"][i]:
            worth = book.divine.get(sl["name"]) if book else None
            price, short = (None, unit) if worth is None else prices.readable(worth, unit, book.rates)
            found[i] = "" if price is None else prices.show(price) + (f" {SHORT[short]}" if short != unit else "")
    return found


class Tip:
    """Which slots the game's item box covers. Where it will open is known before it can be seen:
    above the item, or below when there is no room. What the picture shows then settles it."""
    WIDE, TALL = 620, 340       # half as wide, and as high as such a box gets, in the units of reader.py
    HOLD = 0.3                  # seconds a box still counts after the mouse has left the item

    def __init__(self):
        self.slot = self.tab = self.state = None
        self.looks, self.when = 0, 0.0

    def look(self, st, x, y, now):
        """x, y: the mouse in the game window. Returns the slots to leave empty."""
        rects = [reader.slot_rect(sl, st["origin"], st["scale"]) for sl in st["slots"]]
        at = next((i for i, (a, b, w, h) in enumerate(rects) if a <= x < a + w and b <= y < b + h), None)
        if st["tab"] != self.tab:
            self.tab, self.slot, self.looks = st["tab"], None, 0
        if at is not None:
            if at != self.slot:
                self.slot, self.looks = at, 0
            self.when = now
        elif now - self.when > self.HOLD:
            self.slot = None
        if st is not self.state:
            self.state = st
            self.looks += self.slot is not None and st["hover"] == self.slot
        if self.slot is None:
            return frozenset()
        s, (a, b, w, h) = st["scale"], rects[self.slot]
        left, right = a + w / 2 - self.WIDE * s, a + w / 2 + self.WIDE * s
        top, bottom = b - self.TALL * s, b if b >= self.TALL * s else b + h + self.TALL * s

        def inside():
            return [i for i, (a, b, w, h) in enumerate(rects) if i != self.slot
                    and a + w > left and a < right and b + h > top and b < bottom]
        may = inside()
        if self.looks >= 2:         # seen twice with the box open: only what it really covers
            covered = [rects[i] for i in may if not st["clear"][i] and not st["slots"][i].get("opt")]
            if not covered:
                return frozenset()
            left, top = min(r[0] for r in covered), min(r[1] for r in covered)
            right, bottom = max(r[0] + r[2] for r in covered), max(r[1] + r[3] for r in covered)
            return frozenset(may) & frozenset(inside())
        return frozenset(may)


class Labels(Glass):
    """The value of the stack on every slot, and in blue what one costs of the items not owned."""
    MISSING = QColor("#7fc4ff")

    def __init__(self):
        super().__init__(False)
        self.state, self.rows, self.missing, self.drawn = None, {}, {}, None
        self.under = frozenset()

    def set(self, state, rows, missing):
        new = (state["slots"], state["origin"], state["clear"], rows, missing)
        if new != self.drawn:       # repaint for a change, not for every look
            self.drawn, self.state, self.rows, self.missing = new, state, rows, missing
            self.update()

    def hide_under(self, slots):
        if slots != self.under:
            self.under = slots
            self.update()

    def paintEvent(self, _):
        if self.state:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.draw(p)

    def draw(self, p):
        st, s = self.state, self.state["scale"]
        big = font(19 * s, True)
        for i, price in self.missing.items():
            if i in self.under:
                continue
            p.setPen(QPen(QColor(127, 196, 255, 80), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            x, y, w, h = reader.slot_rect(st["slots"][i], st["origin"], s)
            p.drawRoundedRect(QRectF(x + 2 * s, y + 2 * s, w - 4 * s, h - 4 * s), 4 * s, 4 * s)
            self._fit(p, QRectF(x + 5 * s, y + h - 25 * s, w - 10 * s, 21 * s), price, big, self.MISSING)
        for i, (name, count, each, stack) in self.rows.items():
            if each is None or stack is None or not st["clear"][i] or i in self.under:
                continue
            x, y, w, h = reader.slot_rect(st["slots"][i], st["origin"], s)
            m, tall = 3 * s, 21 * s
            box = QRectF(x + m, y + h - tall - m, w - 2 * m, tall)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(8, 7, 9, 205))
            p.drawRoundedRect(box, 3 * s, 3 * s)
            self._fit(p, box, prices.show(stack), big, GOLD)

    @staticmethod
    def _fit(p, box, text, f, color):
        f = QFont(f)
        while QFontMetricsF(f).horizontalAdvance(text) > box.width() - 2 and f.pixelSize() > 8:
            f.setPixelSize(f.pixelSize() - 1)
        p.setFont(f)
        p.setPen(color)
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


class Bar(Glass):
    """The line under the stash: total, the item under the mouse, and the unit switch."""
    unit_picked = Signal(str)
    menu_wanted = Signal()

    def __init__(self):
        super().__init__(True)
        self.s, self.unit, self.total, self.note, self.item, self.stale = 0.9, "divine", 0.0, "", None, False
        self.partial, self.overall, self.drawn = False, None, None
        self.zones = []
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def set(self, s, unit, total, note, item, stale, partial=False, overall=None):
        new = (s, unit, total, note, item, stale, partial, overall)
        if new != self.drawn:
            self.drawn = new
            self.s, self.unit, self.total, self.note, self.item, self.stale, self.partial, self.overall = new
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw(p)

    def draw(self, p):
        s, w, h = self.s, self.width(), self.height()
        p.setBrush(PANEL)
        p.setPen(QPen(EDGE, 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 5 * s, 5 * s)
        self.zones = []
        # right side: menu, then the three units
        x = w - 34 * s
        self._button(p, QRectF(x, 0, 34 * s, h), "⋯", "menu", False)
        for unit in reversed(prices.UNITS):
            x -= 92 * s
            self._button(p, QRectF(x, 4 * s, 88 * s, h - 8 * s), unit.capitalize(), unit, unit == self.unit)
        right = x - 10 * s
        # left side: the total
        x = 14 * s
        x = self._text(p, x, h, "This tab" if self.overall is not None else "Total", font(18 * s), DIM) + 8 * s
        amount = ("≥ " if self.partial else "") + prices.show(self.total)
        x = self._text(p, x, h, amount, font(26 * s, True), WARN if self.partial or self.stale else GOLD) + 5 * s
        x = self._text(p, x, h, SHORT[self.unit], font(18 * s), UNIT_COLOR[self.unit]) + 18 * s
        if self.overall is not None:
            x = self._text(p, x, h, "All tabs", font(18 * s), DIM) + 8 * s
            x = self._text(p, x, h, prices.show(self.overall), font(26 * s, True), GOLD) + 5 * s
            x = self._text(p, x, h, SHORT[self.unit], font(18 * s), UNIT_COLOR[self.unit]) + 18 * s
        if self.item:
            name, count, each, stack = self.item
            if each is None:
                line, color = f"{name or 'Unknown item'} · no price", WARN
            else:
                line = f"{name} · {prices.show(each)} each"
                if count is not None and count > 1:
                    line += f" · {count} for {prices.show(stack)}"
                color = TEXT
        else:
            line, color = self.note, WARN if self.stale else DIM
        f = font(17 * s)
        p.setFont(f)
        p.setPen(color)
        box = QRectF(x, 0, max(0, right - x), h)
        p.drawText(box, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   QFontMetricsF(f).elidedText(line, Qt.TextElideMode.ElideRight, box.width()))

    def _text(self, p, x, h, text, f, color):
        p.setFont(f)
        p.setPen(color)
        wide = QFontMetricsF(f).horizontalAdvance(text)
        p.drawText(QRectF(x, 0, wide + 2, h), Qt.AlignmentFlag.AlignVCenter, text)
        return x + wide

    def _button(self, p, box, text, key, on):
        self.zones.append((box, key))
        if key != "menu":
            p.setPen(QPen(GOLD if on else QColor(80, 68, 48), 1))
            p.setBrush(QColor(92, 68, 28) if on else QColor(28, 24, 20))
            p.drawRoundedRect(box, 4 * self.s, 4 * self.s)
        p.setFont(font(17 * self.s, on))
        p.setPen(QColor("#fff1cf") if on else TEXT)
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def mousePressEvent(self, e):
        for box, key in self.zones:
            if box.contains(e.position()):
                self.menu_wanted.emit() if key == "menu" else self.unit_picked.emit(key)
                return


# what the game prints on the cards, by the solver's name for the room
CARD = {"Garrison": "Guardhouse", "Commander": "Commander's Chamber", "Armoury": "Depot", "Smithy": "Bronzeworks",
        "Generator": "Dynamo", "Spymaster": "Spymaster's Study", "Synthflesh Lab": "Prosthetic Research",
        "Flesh Surgeon": "Surgeon's Ward", "Alchemy Lab": "Chamber of Souls", "Thaumaturge": "Thaumaturge's Laboratory",
        "Golem Works": "Workshop", "Corruption Chamber": "Crimson Hall", "Treasure Vault": "Sealed Vault",
        "Currency Vault": "Kishara's Vault", "Lineage Gems Vault": "Vault of Reverence", "Augments Vault": "Jiquani's Vault",
        "Tablets Vault": "Tablet Research Vault", "Path": "Halls"}


class TempleView(Glass):
    """The whole proposed path on the console's own tiles, and a short list beside the board."""
    TEAL, BLUE = QColor("#86e6ce"), QColor("#7fc4ff")
    ARMS = {"ne": (1, -1), "se": (1, 1), "sw": (-1, 1), "nw": (-1, -1)}

    def __init__(self):
        super().__init__(False)
        self.msg, self.plan, self.s = None, None, 0.9
        self.art = {}

    def set(self, msg, s):
        if (msg, s) == (self.msg, self.s):
            return
        self.msg, self.s = msg, s
        self.plan = msg if msg and msg["state"] == "plan" else None
        self.update()

    def paintEvent(self, _):
        if self.msg:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            self.draw(p)

    def lines(self):
        m = self.msg
        kind = m["state"]
        if kind == "looking":
            return [("Reading the temple…", DIM)]
        if kind == "unclear":
            tiles = ", ".join(t.split(" ")[0] for t in m["unclear"][:5])
            return [("Can't read every tile", WARN), (f"Check: {tiles}", TEXT), ("Move the mouse off the board, or fix it in the planner.", DIM)]
        if kind == "cards":
            return [("No proposal yet", WARN), ("Open the Room Cards list with ordinary cards in view.", DIM)]
        if kind == "busy":
            return [("The planner is waiting for you", WARN), (m.get("note", ""), TEXT)]
        if kind != "plan":
            return [("Can't read the temple here", WARN), ("Keep the whole board in view.", DIM)]
        out = [("Place now", GOLD)] if m["steps"] else []
        for st in m["steps"]:
            done = st["i"] in m["placed"]
            out.append((f"{'✓' if done else st['n']}  {CARD.get(st['name'], st['name'])}  →  {st['at']}", DIM if done else TEXT))
        if not out and not m["notes"]:
            out = [("Nothing worth placing this turn", TEXT)]
        out += [(n, DIM) for n in m["notes"]]
        if m["later"]:
            need = {}
            for st in m["later"]:
                name = CARD.get(st["name"], st["name"])
                need[name] = need.get(name, 0) + 1
            out.append((f"Then {len(m['later'])} more, the small circles on the board", GOLD))
            out.append((", ".join(f"{n} {name}" for name, n in sorted(need.items(), key=lambda x: -x[1])), TEXT))
            out.append(("Later steps depend on the cards you draw and the rooms you keep.", DIM))
        elif m.get("more"):
            out.append(("Working out the rest of the path…", DIM))
        elif m["route"]:
            out.append(("Teal is the way to the boss.", self.TEAL))
        return out

    def _icon(self, p, st, c, size):
        """The room's own picture; a path is drawn with the exits it needs."""
        if not st["icon"]:
            for width, color in ((size * .34, QColor("#e2c187")), (size * .18, QColor("#53442d"))):
                p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                for arm in st["arms"]:
                    x, y = self.ARMS[arm]
                    p.drawLine(c, QPointF(c.x() + x * size * .38, c.y() + y * size * .32))
            return
        if st["icon"] not in self.art:
            self.art[st["icon"]] = QPixmap(str(HERE / "temple" / "assets" / st["icon"]))
        pm = self.art[st["icon"]]
        p.drawPixmap(QRectF(c.x() - size / 2, c.y() - size / 2, size, size), pm, QRectF(pm.rect()))

    def _circle(self, p, at, r, ring, width):
        p.setPen(QPen(ring, width))
        p.setBrush(QColor(14, 12, 11, 225))
        p.drawEllipse(at, r, r)

    def _mark(self, p, st, c, r, ring, width):
        """A small circle low in the tile with the room in it and its number beside it."""
        at = QPointF(c.x() - r * .45, c.y())
        self._circle(p, at, r, ring, width)
        self._icon(p, st, at, r * 1.65)
        f = font(r * .95, True)
        text = QPainterPath()
        text.addText(QPointF(at.x() + r * 1.2, at.y() + r * .36), f, str(st["n"]))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(10, 8, 6), 3 * self.s))
        p.drawPath(text)
        p.fillPath(text, ring)

    def draw_board(self, p):
        s, m, g = self.s, self.plan, self.plan["geometry"]
        k = self.width() / g["width"]
        dx, dy = g["dx"] * k, g["dy"] * k

        def spot(i):    # the lower half of the tile, so what is in the slot stays visible
            return QPointF(g["x"] * k + (i % 9 - i // 9) * dx, g["y"] * k + (i % 9 + i // 9 + .36) * dy)

        now = {st["i"] for st in m["steps"]} - set(m["placed"])
        for i in m["route"]:
            if i not in now:
                self._circle(p, spot(i), 6 * s, self.TEAL, 2.5 * s)
        for st in m["later"]:
            self._mark(p, st, spot(st["i"]), 15.5 * s, QColor("#b9a27a"), 1.3 * s)
        for st in m["steps"]:
            if st["i"] in now:
                self._mark(p, st, spot(st["i"]), 18 * s, GOLD, 2.6 * s)
        for i in m["upgrades"]:
            c = spot(i)
            at = QPointF(c.x(), c.y() - dy * .82)       # upper corner: a number may be below
            self._circle(p, at, 12 * s, self.BLUE, 2 * s)
            p.setPen(self.BLUE)
            p.setFont(font(16 * s, True))
            p.drawText(QRectF(at.x() - 12 * s, at.y() - 12 * s, 24 * s, 24 * s), Qt.AlignmentFlag.AlignCenter, "↑")

    def draw(self, p):
        s, lines = self.s, self.lines()
        if self.plan:
            self.draw_board(p)
        # the list, on the empty right side of the console
        wide, f, head = 470 * s, font(20 * s), font(19 * s, True)
        flow = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
        fm, inner = QFontMetricsF(f), wide - 36 * s
        tall = [fm.boundingRect(QRectF(0, 0, inner, 9999), flow, t).height() + 9 * s for t, _ in lines]
        x, y = self.width() - wide - 24 * s, 350 * s
        p.setPen(QPen(EDGE, 1))
        p.setBrush(PANEL)
        p.drawRoundedRect(QRectF(x, y, wide, sum(tall) + 62 * s), 7 * s, 7 * s)
        p.setFont(head)
        p.setPen(GOLD)
        title = "Temple proposal" + (f" · {self.plan['strategy']}" if self.plan and self.plan.get("strategy") else "")
        p.drawText(QRectF(x + 18 * s, y + 10 * s, inner, 30 * s), Qt.AlignmentFlag.AlignVCenter, title)
        p.setFont(f)
        y += 48 * s
        for (t, color), h in zip(lines, tall):
            p.setPen(color)
            p.drawText(QRectF(x + 18 * s, y, inner, h), flow, t)
            y += h


class TempleBar(Glass):
    """Three small buttons above the proposal list."""
    BUTTONS = ("refresh", "planner", "toggle")
    pressed = Signal(str)

    def __init__(self):
        super().__init__(True)
        self.s, self.shown = 0.9, True

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        third = self.width() / 3
        for n, text in enumerate(("Refresh", "Open planner", "Hide" if self.shown else "Show")):
            p.setPen(QPen(EDGE, 1))
            p.setBrush(PANEL)
            box = QRectF(n * third + 2, 1, third - 4, self.height() - 2)
            p.drawRoundedRect(box, 5 * self.s, 5 * self.s)
            p.setPen(TEXT)
            p.setFont(font(18 * self.s))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def mousePressEvent(self, e):
        self.pressed.emit(self.BUTTONS[min(2, max(0, int(e.position().x() * 3 / self.width())))])


class MapView(Glass):
    """On the campaign map: a ring around every bonus still to take, and the list of the act."""
    LOOK = {"open": ("○", GOLD), "one": ("?", GOLD), "away": ("–", WARN), "ask": ("·", TEXT), "done": ("✓", DIM)}

    def __init__(self):
        super().__init__(False)
        self.got, self.s, self.text = None, 0.9, ("", [], [])

    def set(self, got, s, text):
        """text: title, rows and notes of the list."""
        if (got, s, text) != (self.got, self.s, self.text):
            self.got, self.s, self.text = got, s, text
            self.update()

    def paintEvent(self, _):
        if self.got:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.draw(p)

    def draw(self, p):
        s = self.s
        p.setBrush(Qt.BrushStyle.NoBrush)
        for m in self.got["marks"]:
            if m["open"]:
                at, r = QPointF(m["x"], m["y"]), m["r"] * 1.45
                for color, wide in ((QColor(0, 0, 0, 190), 6), (GOLD, 3)):
                    p.setPen(QPen(color, wide * s))
                    p.drawEllipse(at, r, r)
        title, rows, notes = self.text
        big, small = font(20 * s, True), font(16 * s)
        fm = QFontMetricsF(small)
        lines = [(*self.LOOK[state], name, f"{reward} · {area}") for state, name, area, reward in rows]
        left = max((fm.horizontalAdvance(x[2]) for x in lines), default=0) + 16 * s
        wide = max([left + 24 * s + fm.horizontalAdvance(x[3]) for x in lines] + [fm.horizontalAdvance(n) for n in notes]
                   + [QFontMetricsF(big).horizontalAdvance(title)]) + 32 * s
        row = 25 * s
        box = QRectF(self.width() - wide - 24 * s, 150 * s, wide, 46 * s + row * (len(lines) + len(notes)) + 8 * s)
        p.setPen(QPen(EDGE, 1))
        p.setBrush(PANEL)
        p.drawRoundedRect(box, 6 * s, 6 * s)
        x, y = box.x() + 16 * s, box.y() + 10 * s

        def write(at, text, f, color):
            p.setFont(f)
            p.setPen(color)
            p.drawText(QRectF(at, y, box.right() - at, row), Qt.AlignmentFlag.AlignVCenter, text)
        write(x, title, big, GOLD)
        y += 34 * s
        for sign, color, name, rest in lines:
            write(x, sign, small, color)
            write(x + 24 * s, name, small, color if color is DIM else TEXT)
            write(x + 24 * s + left, rest, small, DIM)
            y += row
        for n in notes:
            write(x, n, small, DIM)
            y += row


class VaultView(Glass):
    """The uniques of the Reliquary Vaults you pointed at: picture, name and price, newest first."""
    ROW, WIDE = 62, 470

    def __init__(self):
        super().__init__(False)
        self.rows, self.s, self.art = [], 0.9, {}

    def set(self, rows, s):
        """rows: [(name, price, note)]"""
        if (rows, s) != (self.rows, self.s):
            self.rows, self.s = rows, s
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.draw(p)

    def draw(self, p):
        s = self.s
        for i, (name, price, note) in enumerate(self.rows):
            box = QRectF(1, i * self.ROW * s + 1, self.WIDE * s - 2, (self.ROW - 4) * s)
            p.setPen(QPen(EDGE, 1))
            p.setBrush(PANEL)
            p.drawRoundedRect(box, 6 * s, 6 * s)
            if name not in self.art:
                pm = QPixmap()
                pm.loadFromData(uniques.picture(name) or b"")
                self.art[name] = pm
            pm, side = self.art[name], 50 * s
            if not pm.isNull():
                k = side / max(pm.width(), pm.height())
                w, h = pm.width() * k, pm.height() * k
                p.drawPixmap(QRectF(box.x() + 8 * s + (side - w) / 2, box.center().y() - h / 2, w, h), pm, QRectF(pm.rect()))
            left = box.x() + 68 * s
            f = font(20 * s, True)
            wide = QFontMetricsF(f).horizontalAdvance(price)
            p.setFont(f)
            p.setPen(GOLD)
            p.drawText(QRectF(box.right() - wide - 14 * s, box.y(), wide + 2, box.height()), Qt.AlignmentFlag.AlignVCenter, price)
            room = box.right() - wide - 26 * s - left
            for y, text, f, color in ((6, name or "Reliquary Vault", font(18 * s, True), TEXT), (30, note, font(14 * s), DIM)):
                p.setFont(f)
                p.setPen(color)
                p.drawText(QRectF(left, box.y() + y * s, room, 24 * s), Qt.AlignmentFlag.AlignVCenter,
                           QFontMetricsF(f).elidedText(text, Qt.TextElideMode.ElideRight, room))


class CrystalView(Glass):
    """How many Energised Crystals are left, in one small line at the bottom of the screen."""

    def __init__(self):
        super().__init__(False)
        self.text, self.s = ("", ""), 0.9

    def set(self, count, limit, s):
        runs, over = divmod(count, crystals.PER_RUN)
        left = f"{runs} temple run{'s' if runs != 1 else ''} left"
        need = "full, run a temple" if count >= limit > crystals.PER_RUN else f"{crystals.PER_RUN - over} more for the next"
        if (((f"{count} crystals", f"{left} · {need}")), s) != (self.text, self.s):
            self.text, self.s = (f"{count} crystals", f"{left} · {need}"), s
            self.update()

    def width_for(self, s):
        return (QFontMetricsF(font(17 * s, True)).horizontalAdvance(self.text[0])
                + QFontMetricsF(font(15 * s)).horizontalAdvance(self.text[1]) + 36 * s)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw(p)

    def draw(self, p):
        s, h, x = self.s, 28 * self.s, 12 * self.s
        p.setPen(QPen(EDGE, 1))
        p.setBrush(PANEL)
        p.drawRoundedRect(QRectF(.5, .5, self.width_for(s) - 1, h - 1), 5 * s, 5 * s)
        for text, f, color in zip(self.text, (font(17 * s, True), font(15 * s)), (GOLD, TEXT)):
            p.setFont(f)
            p.setPen(color)
            wide = QFontMetricsF(f).horizontalAdvance(text)
            p.drawText(QRectF(x, 0, wide + 2, h), Qt.AlignmentFlag.AlignVCenter, text)
            x += wide + 12 * s


class ItemView(Glass):
    """The item under the mouse: the price of one, and what it does in the game's own words."""
    WIDE = 400

    def __init__(self):
        super().__init__(False)
        self.parts, self.s = [], 0.9
        try:
            self.about = json.loads((HERE / "data" / "about.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.about = {}

    def set(self, name, count, each, stack, unit, owned, s):
        """each: (price of one, its unit) or None. Returns how high the box has to be."""
        short = SHORT[unit]
        parts = [(name, font(20 * s, True), GOLD),
                 (f"1 = {prices.show(each[0])} {SHORT[each[1]]}" if each else "No price on poe.ninja", font(24 * s, True), TEXT if each else DIM)]
        if not owned:
            parts.append(("You don't own this", font(16 * s), Labels.MISSING))
        elif count is None:
            parts.append(("The amount can't be read", font(16 * s), WARN))
        else:
            parts.append((f"You have {count}" + (f" = {prices.show(stack)} {short}" if stack is not None else ""), font(16 * s), DIM))
        if name in self.about:
            parts.append((self.about[name], font(16 * s), TEXT))
        if (parts, s) != (self.parts, self.s):
            self.parts, self.s = parts, s
            self.update()
        return self.lay(None)

    def lay(self, p):
        """Draws the parts under each other, or with p None only measures them."""
        s, y = self.s, 12 * self.s
        wrap = int(Qt.TextFlag.TextWordWrap) | int(Qt.AlignmentFlag.AlignLeft.value)
        for text, f, color in self.parts:
            room = QRectF(16 * s, y, (self.WIDE - 32) * s, 4000)
            tall = QFontMetricsF(f).boundingRect(room, wrap, text).height()
            if p:
                p.setFont(f)
                p.setPen(color)
                p.drawText(QRectF(room.x(), y, room.width(), tall + 2), wrap, text)
            y += tall + 5 * s
        return y + 8 * s

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(EDGE, 1))
        p.setBrush(PANEL)
        p.drawRoundedRect(QRectF(.5, .5, self.width() - 1, self.height() - 1), 6 * self.s, 6 * self.s)
        self.lay(p)


class StashesButton(Glass):
    """A round button beside the X of the stash: opens and closes the list of all tabs."""
    AT, SIZE = (882, 101), 40       # its middle, in the units of reader.py; the X is at 930

    pressed = Signal()

    def __init__(self):
        super().__init__(True)
        self.on = self.over = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set(self, on):
        if on != self.on:
            self.on = on
            self.update()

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
        d = min(self.width(), self.height())
        lit = self.on or self.over
        p.setPen(QPen(GOLD if lit else EDGE, d * .07))
        p.setBrush(QColor(110, 80, 28) if self.on else QColor(28, 22, 16))
        p.drawEllipse(QRectF(d * .06, d * .06, d * .88, d * .88))
        p.setFont(font(d * .58, True))
        p.setPen(QColor("#fff1cf") if lit else GOLD)
        p.drawText(QRectF(0, 0, d, d * .97), Qt.AlignmentFlag.AlignCenter, "$")


class StashesView(Glass):
    """What every stash tab is worth, in a list beside the open stash."""
    WIDE, ROW, HEAD = 330, 29, 46

    def __init__(self):
        super().__init__(False)
        self.rows, self.total, self.open, self.unit, self.s = [], 0.0, None, "divine", 0.9

    def set(self, rows, total, open_tab, unit, s):
        """rows: [(tab, worth)], and a last one without a worth for the tabs never opened"""
        new = (rows, total, open_tab, unit, s)
        if new != (self.rows, self.total, self.open, self.unit, self.s):
            self.rows, self.total, self.open, self.unit, self.s = new
            self.update()

    def height_for(self, count, s):
        return (self.HEAD + count * self.ROW + 52) * s

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw(p)

    def draw(self, p):
        s, w, h = self.s, self.WIDE * self.s, self.height_for(len(self.rows), self.s)
        p.setPen(QPen(EDGE, 1))
        p.setBrush(PANEL)
        p.drawRoundedRect(QRectF(.5, .5, w - 1, h - 1), 6 * s, 6 * s)

        def line(y, tall, left, right, f, color, worth):
            for text, side, c in ((left, Qt.AlignmentFlag.AlignLeft, color), (right, Qt.AlignmentFlag.AlignRight, worth)):
                p.setFont(f)
                p.setPen(c)
                p.drawText(QRectF(16 * s, y, w - 32 * s, tall), side | Qt.AlignmentFlag.AlignVCenter, text)

        line(4 * s, 38 * s, "All stash tabs", SHORT[self.unit], font(18 * s, True), GOLD, DIM)
        y = self.HEAD * s
        for tab, worth in self.rows:
            if tab == self.open:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(92, 68, 28, 170))
                p.drawRoundedRect(QRectF(7 * s, y, w - 14 * s, self.ROW * s), 4 * s, 4 * s)
            seen = worth is not None
            line(y, self.ROW * s, tab, prices.show(worth) if seen else "not opened yet",
                 font((17 if seen else 15) * s, seen and tab == self.open), TEXT if seen else DIM, GOLD if seen else DIM)
            y += self.ROW * s
        p.setPen(QPen(QColor(80, 68, 48), 1))
        p.drawLine(QPointF(16 * s, y + 5 * s), QPointF(w - 16 * s, y + 5 * s))
        line(y + 6 * s, 42 * s, "Total", f"{prices.show(self.total)} {SHORT[self.unit]}", font(22 * s, True), TEXT, GOLD)


class Planner(QMainWindow):
    """Lies over the game, and like the overlay it stays out of our own pictures."""
    closed = Signal()

    def __init__(self):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)

    def showEvent(self, e):
        screen.hide_from_capture(self.winId())
        super().showEvent(e)

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)


class HotKeys(QObject, QAbstractNativeEventFilter):
    """Ctrl+Alt shortcuts, claimed only while the game is in front."""
    hit = Signal(str)
    KEYS = {1: ("U", "unit"), 2: ("H", "labels"), 3: ("T", "planner"), 4: ("S", "tracker"), 5: ("M", "missing"), 6: ("R", "refresh"),
            7: ("G", "sheet"), 8: ("F", "find")}
    ONE = 9         # the number of the single key for the sheet, if the player picked one

    def __init__(self):
        QObject.__init__(self)
        QAbstractNativeEventFilter.__init__(self)
        self.on, self.single = False, None

    def pick(self, key):
        """One key, F1 to F11, that opens the sheet as well (Windows keeps F12). None: only Ctrl+Alt+G."""
        was, self.single = self.on, key
        self.claim(False)
        self.claim(was)

    def claim(self, on):
        if on == self.on:
            return
        self.on = on
        if not on:
            screen.user.UnregisterHotKey(None, self.ONE)
        elif self.single:
            screen.user.RegisterHotKey(None, self.ONE, 0x4000, 0x6F + int(self.single[1:]))
        for n, (key, _) in self.KEYS.items():
            if on:
                screen.user.RegisterHotKey(None, n, 0x0001 | 0x0002 | 0x4000, ord(key))
            else:
                screen.user.UnregisterHotKey(None, n)

    def nativeEventFilter(self, kind, message):
        if kind == b"windows_generic_MSG":
            msg = screen.W.MSG.from_address(int(message))
            if msg.message == 0x0312 and not msg.hWnd and (msg.wParam in self.KEYS or msg.wParam == self.ONE):
                self.hit.emit("sheet" if msg.wParam == self.ONE else self.KEYS[msg.wParam][1])
                return True, 0
        return False, 0


class App(QObject):
    book_ready = Signal(object)
    leagues_ready = Signal(object)
    uniques_ready = Signal(object)
    log_ready = Signal(object)              # the game's log, read once in the background
    update_seen = Signal(object, str)       # the newer version or None, what went wrong
    update_loaded = Signal(object, str)     # True: ready, False: needs the full package

    def __init__(self, qt):
        super().__init__()
        self.qt = qt
        STORE.mkdir(parents=True, exist_ok=True)
        self.cfg = {"unit": "divine", "labels": True, "league": None, "temple": True, "map": True, "crystals": None, "show_crystals": True, "share": False, "updates": True, "track": True, "overall": False, "missing": True,
                    "sheet_tab": True, "sheet_key": None, "sheet_at": None, "marks": {}, "copied": True, "areas": True}
        try:
            self.cfg.update(json.loads((STORE / "settings.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        if self.cfg["unit"] not in prices.UNITS:
            self.cfg["unit"] = "divine"
        self.book = None
        self.failed = False
        self.fetching = False
        self.leagues = []
        self.newer, self.updating, self.asked, self.restart = None, False, 0.0, False
        self.rect = self.state = None
        self.tracker, self.tracker_window = tracker.Tracker(STORE / "tracker.json"), None
        self.track_open = self.track_new = None     # the tab being looked at; its contents not yet stored
        self.track_wait = QTimer(self, singleShot=True)
        self.track_wait.timeout.connect(self.track_store)
        self.labels, self.bar = Labels(), Bar()
        self.view, self.view_bar = TempleView(), TempleBar()
        self.temple = self.planner = None
        screen.shared = self.cfg["share"]
        self.map_view = MapView()
        self.vault_view, self.vaults, self.unique_prices = VaultView(), [], None
        self.asking = False
        self.crystal_view = CrystalView()
        self.stashes_view, self.stashes_button = StashesView(), StashesButton()
        self.item_view = ItemView()
        self.tip = Tip()
        self.pointer = QTimer(self, interval=30)
        self.pointer.timeout.connect(self.follow_mouse)
        self.stashes_button.pressed.connect(self.toggle_stashes)
        self.history, self.listed = history.History(), False
        self.sheet = sheet.Sheet(self.cfg["marks"])
        self.sheet_window, self.sheet_back, self.judge = None, False, itemcheck.Judge(self.sheet)
        self.sheet_button, self.card, self.notice = sheet_view.SheetButton(), sheet_view.ItemCard(), sheet_view.Notice()
        self.sheet_button.pressed.connect(self.toggle_sheet)
        self.card.asked.connect(self.card_button)
        self.checked, self.unique_facts = None, {}
        self.place = history.Place()        # the area the player is in, from the game's log
        self.unique_rows, self.over_game = [], False
        self.log_ready.connect(self.got_log)
        threading.Thread(target=self._read_log, daemon=True).start()
        self.steps = QTimer(self, interval=1500)
        self.steps.timeout.connect(self.follow_player)
        qt.clipboard().dataChanged.connect(self.on_copied)
        self.slow = QTimer(self, singleShot=True, interval=900)
        self.slow.timeout.connect(self.on_slow)
        self.console_open = False
        self.shown = True

        self.bar.unit_picked.connect(self.set_unit)
        self.bar.menu_wanted.connect(lambda: self.menu.popup(QCursor.pos()))
        self.view_bar.pressed.connect(self.temple_button)
        self.book_ready.connect(self.got_book)
        self.leagues_ready.connect(self.got_leagues)

        self.update_seen.connect(self.on_update_seen)
        self.update_loaded.connect(self.on_update_loaded)

        self.keys = HotKeys()
        self.keys.single = self.cfg["sheet_key"]
        qt.installNativeEventFilter(self.keys)
        self.keys.hit.connect(self.hotkey)

        self.tray = QSystemTrayIcon(self.icon(), self)
        self.menu = QMenu()
        self.build_menu()
        self.tray.setContextMenu(self.menu)
        self.tray.show()

        self.clock = QTimer(self)
        self.clock.timeout.connect(self.refresh_prices)
        self.clock.timeout.connect(self.look_for_update)
        self.clock.timeout.connect(self.draw_tracker)
        self.clock.start(60_000)
        self.idle = QTimer(self, singleShot=True, interval=180_000)
        self.idle.timeout.connect(self.drop_temple)
        self.refresh_prices()
        self.look_for_update()

        self.watch = Watcher()
        self.watch.want_console = self.cfg["temple"]
        self.watch.game.connect(self.on_game)
        self.watch.stash.connect(self.on_stash)
        self.watch.console_open.connect(self.on_console_open)
        self.watch.console.connect(self.on_console)
        self.watch.vault.connect(self.on_vault)
        self.watch.crystals.connect(self.on_crystals)
        self.uniques_ready.connect(self.got_uniques)
        self.watch.want_map = self.cfg["map"]
        self.watch.campaign.connect(self.on_map)
        self.watch.start(Watcher.Priority.LowPriority)

    # ---------- settings and menu ----------
    def save(self):
        (STORE / "settings.json").write_text(json.dumps(self.cfg), encoding="utf-8")

    @staticmethod
    def icon():
        pm = QPixmap(64, 64)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor("#2a2016"))
        p.setPen(QPen(GOLD, 5))
        p.drawEllipse(5, 5, 54, 54)
        p.setFont(font(34, True))
        p.setPen(GOLD)
        p.drawText(QRectF(0, 0, 64, 62), Qt.AlignmentFlag.AlignCenter, "D")
        p.end()
        return QIcon(pm)

    def build_menu(self):
        m = self.menu
        m.clear()

        def add(text, fn, on=None, group=None, to=m):
            a = QAction(text, to)
            if on is not None:
                a.setCheckable(True)
                a.setChecked(on)
            if group:
                group.addAction(a)
            a.triggered.connect(fn)
            to.addAction(a)

        units = QActionGroup(m)
        for u in prices.UNITS:
            add(f"Show in {u.capitalize()} Orbs", lambda _=0, u=u: self.set_unit(u), u == self.cfg["unit"], units)
        m.addSeparator()
        add("Cheat sheet\tCtrl+Alt+G", self.toggle_sheet)
        add("Search the cheat sheet\tCtrl+Alt+F", self.find_in_sheet)
        one = m.addMenu("One key for the cheat sheet")
        keys = QActionGroup(one)
        for k in (None, *(f"F{n}" for n in range(1, 12))):
            add(k or "None", lambda _=0, k=k: self.set_sheet_key(k), k == self.cfg["sheet_key"], keys, one)
        add("The ? at the edge of the game", lambda: self.flip("sheet_tab"), self.cfg["sheet_tab"])
        add("Explain items I copy (Ctrl+C)", lambda: self.flip("copied"), self.cfg["copied"])
        add("Tell me about each new area", lambda: self.flip("areas"), self.cfg["areas"])
        m.addSeparator()
        add("Worth on the slots\tCtrl+Alt+H", lambda: self.hotkey("labels"), self.cfg["labels"])
        add("Mark items I don't own", self.toggle_missing, self.cfg["missing"])
        add("Temple proposals", self.toggle_temple, self.cfg["temple"])
        add("Visible in screen share", self.toggle_share, self.cfg["share"])
        add("Temple crystals on the screen", self.toggle_crystals, self.cfg["show_crystals"])
        add("Missing bonuses on the campaign map", self.toggle_map, self.cfg["map"])
        add("What am I missing\tCtrl+Alt+M", self.show_missing)
        add("Read the temple again\tCtrl+Alt+R", self.refresh_temple)
        add("Temple planner\tCtrl+Alt+T", self.open_planner)
        add("Stash tracker\tCtrl+Alt+S", self.open_tracker)
        add("Worth of all tabs beside the stash", self.toggle_stashes, self.cfg["overall"])
        add("Keep stash history", self.toggle_track, self.cfg["track"])
        m.addSeparator()
        sub = m.addMenu("League")
        group = QActionGroup(sub)
        for name in self.leagues or [self.cfg["league"] or "Loading…"]:
            add(name, lambda _=0, n=name: self.set_league(n), name == self.cfg["league"], group, sub)
        add("Refresh prices", lambda: self.refresh_prices(True))
        m.addSeparator()
        if update.repository():
            if self.newer:
                add("Updating…" if self.updating else f"Update to {self.newer['version']} and restart", self.get_update)
            else:
                add(f"Look for updates now (this is {update.version()})", lambda: self.look_for_update(True))
            add("Look for updates once a day", self.toggle_updates, self.cfg["updates"])
            m.addSeparator()
        add("Quit", self.quit)

    def toggle_share(self):
        self.cfg["share"] = screen.shared = not self.cfg["share"]
        self.save()
        self.build_menu()
        for w in self.qt.topLevelWidgets():
            if isinstance(w, (Glass, Planner)) and w.isVisible():
                screen.hide_from_capture(w.winId())

    def hotkey(self, what):
        if what == "unit":
            self.set_unit(prices.UNITS[(prices.UNITS.index(self.cfg["unit"]) + 1) % 3])
        elif what == "labels":
            self.cfg["labels"] = not self.cfg["labels"]
            self.save()
            self.build_menu()
            self.draw_stash()
        elif what == "tracker":
            self.open_tracker()
        elif what == "refresh":
            self.refresh_temple()
        elif what == "missing":
            self.show_missing()
        elif what == "sheet":
            self.toggle_sheet()
        elif what == "find":
            self.find_in_sheet()
        else:
            self.open_planner()

    def set_unit(self, unit):
        self.cfg["unit"] = unit
        self.save()
        self.build_menu()
        self.draw_stash()
        self.draw_tracker()
        self.draw_vaults()
        self.draw_sheet()

    def set_league(self, name):
        if name not in self.leagues or name == self.cfg["league"]:
            return
        self.track_flush()          # what is on screen belongs to the league it was read in
        self.track_open = None
        self.cfg["league"] = name
        self.book = None
        self.save()
        self.build_menu()
        self.draw_stash()
        self.refresh_prices(True)

    def toggle_temple(self):
        self.cfg["temple"] = self.watch.want_console = not self.cfg["temple"]
        self.save()
        self.build_menu()
        self.draw_temple()

    # ---------- updates: found by itself, installed only when asked ----------
    def toggle_updates(self):
        self.cfg["updates"] = not self.cfg["updates"]
        self.save()
        self.build_menu()

    def look_for_update(self, now=False):
        if not update.repository() or self.newer:
            return
        if not now and (not self.cfg["updates"] or self.asked and time.monotonic() - self.asked < update.EVERY):
            return
        self.asked = time.monotonic()

        def work():
            try:
                found, wrong = update.check(), ""
            except Exception as e:
                print("update:", e, file=sys.stderr)
                found, wrong = None, "GitHub can't be reached"
            self.update_seen.emit(found, (wrong or "This is the newest version") if now else "")
        threading.Thread(target=work, daemon=True).start()

    def on_update_seen(self, found, say):
        if found:
            self.newer = found
            self.tray.setToolTip(f"Version {found['version']} is available: right-click to update")
            self.build_menu()
            say = say and f"Version {found['version']} is available: right-click the icon to update"
        if say:
            self.tray.showMessage("PoE2 Stash Overlay", say, self.icon())

    def get_update(self):
        if self.updating:
            return
        self.updating = True
        self.build_menu()

        def work():
            try:
                self.update_loaded.emit(update.download(self.newer), "")
            except Exception as e:
                print("update:", e, file=sys.stderr)
                self.update_loaded.emit(None, str(e))
        threading.Thread(target=work, daemon=True).start()

    def on_update_loaded(self, ready, wrong):
        self.updating = False
        if ready:
            self.restart = True
            self.quit()
            return
        self.build_menu()
        if ready is False:
            QDesktopServices.openUrl(QUrl(f"https://github.com/{update.repository()}/releases/latest"))
            wrong = "This update needs the full download. Its page is open in your browser."
        self.tray.showMessage("PoE2 Stash Overlay", wrong, self.icon())

    # ---------- prices ----------
    def refresh_prices(self, now=False):
        if self.fetching or (not now and self.book and time.time() - self.book.when < prices.REFRESH):
            return
        # nobody is looking: leave the price site alone
        if not now and self.book and self.rect is None:
            return
        self.fetching = True
        threading.Thread(target=self._fetch, args=(self.cfg["league"],), daemon=True).start()

    def _fetch(self, league):
        try:
            names = prices.leagues()
            self.leagues_ready.emit(names)
            league = league if league in names else names[0]
            book = prices.fetch(league)
            prices.save(book, STORE / "prices.json")
            self.book_ready.emit(book)
        except Exception as e:      # offline, site down, format changed: say so and keep the last prices
            print("prices:", e, file=sys.stderr)
            self.book_ready.emit(prices.load(STORE / "prices.json", league))

    def got_leagues(self, names):
        self.leagues = names
        if self.cfg["league"] not in names:
            self.track_flush()
            self.track_open = None
            self.cfg["league"] = names[0]
            self.save()
        self.build_menu()

    def got_book(self, book):
        self.fetching = False
        self.failed = book is None or time.time() - book.when > 120
        if book and book.league == self.cfg["league"] and (not self.book or book.when >= self.book.when):
            self.book = book
            self.tracker.set_book(book)
            self.draw_tracker()
        self.draw_stash()
        self.draw_sheet()
        if self.sheet_window and self.sheet_window.isVisible():
            self.refresh_uniques()
        if book and book.league != self.cfg["league"]:
            self.refresh_prices(True)   # the league was changed while this was loading

    def price_note(self, unknown):
        if not self.book:
            return ("No prices: poe.ninja can't be reached", True) if self.failed else ("Loading prices…", False)
        age = int((time.time() - self.book.when) / 60)
        note = f"{unknown} not priced · " if unknown else ""
        note += "prices from " + time.strftime("%H:%M" if age < 720 else "%d %b %H:%M", time.localtime(self.book.when))
        note += " · " + self.book.league
        return note, age > 45

    # ---------- the stash ----------
    def on_game(self, rect):
        self.rect = rect
        self.keys.claim(rect is not None)
        self.draw_sheet_button()
        if rect is None:
            self.steps.stop()
            for w in (self.labels, self.bar, self.view, self.view_bar, self.map_view, self.vault_view, self.crystal_view, self.stashes_view, self.stashes_button, self.item_view, self.notice):
                w.hide()
            QTimer.singleShot(300, self.leave_sheet)
        else:
            self.steps.start()
            self.follow_player()
            if self.sheet_back and self.sheet_window:
                self.sheet_window.show()
            self.sheet_back = False
            self.draw_crystals()
            self.refresh_prices()

    def on_stash(self, state):
        self.state = state
        self.draw_stash()
        self.track(state)

    # ---------- the tracker ----------
    def track(self, state):
        """Stores a tab once it has been read in full and stands still."""
        league = self.cfg["league"]
        if not state or state["guild"] or not self.cfg["track"] or not league:
            self.track_flush()
            self.track_open = None
            return
        if self.track_open is None or self.track_open[0] != state["tab"]:
            self.track_flush()
            self.track_open = [state["tab"], None]      # the tab, and what was stored of it
        tab, stored = self.track_open
        held = tracker.contents(state, self.tracker.league(league)["tabs"].get(tab, {}).get("items"))
        if held is None or held == (self.track_new[2] if self.track_new else stored):
            return
        self.track_new = (league, tab, held)
        # the first look at a tab has to last; later changes were already seen twice
        self.track_wait.start(1500 if stored is None else 500)

    def track_flush(self):
        """The stash was closed: keep a change that was already certain."""
        if self.track_new and self.track_open and self.track_open[1] is not None:
            self.track_store()
        self.track_wait.stop()
        self.track_new = None

    def track_store(self):
        if not self.track_new:
            return
        (league, tab, held), self.track_new = self.track_new, None
        self.track_open = [tab, held]
        try:
            self.tracker.record(league, tab, held)
        except OSError as e:
            print("tracker:", e, file=sys.stderr)
        self.draw_tracker()
        self.draw_stash()       # the overall total

    def toggle_missing(self):
        self.cfg["missing"] = not self.cfg["missing"]
        self.save()
        self.build_menu()
        self.draw_stash()

    def toggle_stashes(self):
        self.cfg["overall"] = not self.cfg["overall"]
        self.save()
        self.build_menu()
        self.draw_stash()

    def toggle_track(self):
        self.cfg["track"] = not self.cfg["track"]
        self.save()
        self.build_menu()
        self.track(self.state)

    def draw_tracker(self):
        if self.tracker_window:
            self.tracker_window.show_now(self.cfg["league"] or "", self.cfg["unit"])

    def open_tracker(self):
        if self.tracker_window:
            self.tracker_window.raise_()
            return
        from tracker_view import TrackerWindow
        self.tracker_window = w = TrackerWindow(self.tracker)
        w.setWindowIcon(self.icon())
        w.unit_picked.connect(self.set_unit)
        w.closed.connect(self.tracker_closed)
        self.beside_game(w, 980, 760)
        self.draw_tracker()
        w.show()
        w.raise_()

    def tracker_closed(self):
        self.tracker_window.deleteLater()
        self.tracker_window = None

    def draw_stash(self):
        st = self.state
        if not st or not self.rect:
            self.pointer.stop()
            self.labels.hide()
            self.bar.hide()
            self.stashes_view.hide()
            self.stashes_button.hide()
            self.item_view.hide()
            return
        gx, gy, gw, gh = self.rect
        s, unit = st["scale"], self.cfg["unit"]
        rows, total, unknown = valued(st, self.book, unit)
        pw, ph = reader.panel_size(gh)
        if self.cfg["labels"]:
            self.labels.place(gx, gy, pw, ph)
            self.labels.set(st, rows, not_owned(st, self.book, unit) if self.cfg["missing"] else {})
            self.follow_mouse()
            if not self.labels.isVisible():
                self.labels.show()
            if not self.pointer.isActive():
                self.pointer.start()
        else:
            self.pointer.stop()
            self.labels.hide()
        bottom = st["origin"][1] - reader.ORIGIN[1] * s + 1130 * s
        lowest = max(st["origin"][1] + (sl["y"] + sl["h"]) * s for sl in st["slots"] if not sl.get("opt"))
        self.bar.place(gx + 40 * s, gy + max(bottom, lowest + 6 * s), 916 * s, 38 * s)
        note, stale = self.price_note(unknown)
        if st["unseen"] and self.book:
            note, stale = f"{st['unseen']} slots still covered · " + note, True
        # the slots already say it all; the item under the mouse is only named when they are off
        item = None if self.cfg["labels"] else rows.get(st["hover"])
        league, overall = self.cfg["league"], None
        if self.cfg["track"] and not st["guild"] and self.tracker.rates and self.tracker.price_league == league \
                and self.tracker.league(league)["tabs"]:
            overall = self.tracker.total(league) * self.tracker.rates[unit]
        self.bar.set(s, unit, total, note, item, stale, bool(st["unseen"] or unknown), overall)
        if not self.bar.isVisible():
            self.bar.show()
        self.draw_item(st, rows, gx + pw + 14 * s, gy + ph - 20 * s, s)
        v, b = self.stashes_view, self.stashes_button
        if overall is None:
            b.hide()
            v.hide()
            return
        b.set(self.cfg["overall"])
        b.place(gx + (b.AT[0] - b.SIZE / 2) * s, gy + (b.AT[1] - b.SIZE / 2) * s, b.SIZE * s, b.SIZE * s)
        if not b.isVisible():
            b.show()
        if not self.cfg["overall"]:
            v.hide()
            return
        rate = self.tracker.rates[unit]
        rows = [(tab, worth * rate) for tab, worth, _ in self.tracker.tabs(league)]
        left = sum(lay["tab"] not in dict(rows) for lay in reader.LAYOUTS)
        if left:
            rows.append((f"{left} more tab{'s' if left > 1 else ''}", None))
        v.set(rows, overall, st["tab"], unit, s)
        v.place(gx + pw + 14 * s, gy + 150 * s, v.WIDE * s, v.height_for(len(rows), s))
        if not v.isVisible():
            v.show()

    def follow_mouse(self):
        """Hides the numbers under the game's own item box, at once when the mouse gets to an item."""
        st = self.state
        if not st or not self.rect:
            return
        x, y = screen.cursor()
        self.labels.hide_under(self.tip.look(st, x - self.rect[0], y - self.rect[1], time.monotonic()))

    def draw_item(self, st, rows, x, bottom, s):
        """The box about the item under the mouse, beside the stash."""
        v, i, unit = self.item_view, st["hover"], self.cfg["unit"]
        slot = st["slots"][i] if i is not None else None
        name, count, _, stack = rows.get(i, (slot and not slot.get("opt") and slot["name"], 0, None, None))
        if not name:
            v.hide()
            return
        worth = self.book.divine.get(name) if self.book else None
        each = None if worth is None else prices.readable(worth, unit, self.book.rates)
        tall = v.set(name, count, each, stack, unit, i in rows, s)
        v.place(x, bottom - tall, v.WIDE * s, tall)
        if not v.isVisible():
            v.show()

    # ---------- the campaign map ----------
    def on_map(self, got):
        if not got or not self.rect or not self.cfg["map"]:
            self.map_view.hide()
            return
        self.listed = False
        me = self.character()
        title, rows, note = mapreader.summary(got, history.known(me) if me else {})
        if me and got["act"]:       # the buffs are not in the log, so remember what the map showed
            seen = self.cfg.setdefault("seen", {}).setdefault(me.name, {})
            new = {name: state for state, name, *_ in rows if state in ("open", "done")}
            if new.items() - seen.items():
                seen.update(new)
                self.save()
        states = {r[0] for r in rows}
        self.show_list(got, title, rows, [n for n in (
            note, "– you have not been in that area yet" if "away" in states else "",
            "· the map does not show these, check them yourself" if "ask" in states else "") if n])

    def show_list(self, got, title, rows, notes):
        self.map_view.place(*self.rect)
        self.map_view.set(got, reader.scale_for(self.rect[3]), (title, rows, notes))
        self.map_view.show()

    def _read_log(self):
        h = history.History()
        try:
            h.read()
        except OSError as e:
            print("log:", e, file=sys.stderr)
        self.log_ready.emit(h)

    def got_log(self, h):
        if h.at > self.history.at:
            self.history = h

    def character(self):
        """The character played last, from the game's log file, or None."""
        try:
            self.history.read()
        except OSError:
            print("the game's log file could not be read")
        me = self.history.now
        return me if me and me.name else None

    def show_missing(self):
        """The list for all acts at once; the same key closes it."""
        if not self.rect or (self.listed and self.map_view.isVisible()):
            self.map_view.hide()
            self.listed = False
            return
        me = self.character()
        if not me:
            self.show_list({"act": None, "marks": []}, "The game's log file was not found", [], [])
        else:
            sure, unsure, done = history.missing(me, self.cfg.get("seen", {}).get(me.name, {}))
            row = lambda state, r: (state, r[1], f"Act {r[0]}, {r[2]}" if r[0] < 7 else r[2], r[3])
            self.show_list({"act": None, "marks": []}, f"Level {me.level} character: {len(sure)} missing",
                           [row("open", r) for r in sure] + [row("ask", r) for r in unsure],
                           [f"{len(done)} more you already have"]
                           + ["· open that act's map (U) once and I will know"] * bool(unsure))
        self.listed = True

    def toggle_map(self):
        self.cfg["map"] = self.watch.want_map = not self.cfg["map"]
        self.save()
        self.build_menu()

    # ---------- the temple ----------
    def on_console_open(self, is_open):
        self.console_open = is_open
        self.vaults = []
        self.draw_vaults()
        self.draw_crystals()
        if is_open:
            self.refresh_uniques()
            self.idle.stop()
            self.view.set({"state": "looking"}, reader.scale_for(self.rect[3]) if self.rect else 0.9)
        else:
            self.idle.start()
            self.slow.stop()
            if self.temple:
                self.temple.forget()
        self.draw_temple()

    def on_console(self, got):
        rgb, rect = got
        if not self.console_open or not self.cfg["temple"]:
            return
        self.start_temple()
        h, w, _ = rgb.shape
        img = QImage(rgb.tobytes(), w, h, w * 3, QImage.Format.Format_RGB888)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "BMP")
        self.temple.look(bytes(buf.data()))
        self.slow.start()

    # the crystals that power the temple
    def on_crystals(self, count, limit):
        self.cfg["crystals"] = [count, limit]
        self.save()
        self.draw_crystals()

    def toggle_crystals(self):
        self.cfg["show_crystals"] = not self.cfg["show_crystals"]
        self.save()
        self.build_menu()
        self.draw_crystals()

    def draw_crystals(self):
        got, v = self.cfg["crystals"], self.crystal_view
        if not (got and self.rect and self.cfg["show_crystals"]):
            v.hide()
            return
        gx, gy, gw, gh = self.rect
        s = reader.scale_for(gh)
        v.set(*got, s)
        w = v.width_for(s)
        # beside the console's own counter; while playing, low in the middle above the experience bar
        x = gx + gw / 2 + (.10 * gh if self.console_open else -w / 2)
        v.place(x, gy + (.948 if self.console_open else .958) * gh, w + 1, 28 * s + 1)
        v.show()

    # the unique in a Reliquary Vault
    def on_vault(self, name):
        if not self.console_open or not self.cfg["temple"]:
            return
        self.refresh_uniques()
        if name or not self.vaults:
            self.vaults = [name] + [v for v in self.vaults if v and v != name][:2]
        self.draw_vaults()

    def refresh_uniques(self):
        got = self.unique_prices
        if self.asking or not self.book or got and got["league"] == self.cfg["league"] and time.time() - got["when"] < 1800:
            return
        self.asking, league = True, self.cfg["league"]

        def load():
            try:
                pages = prices.unique_pages(league)
                found, what = prices.parse_uniques(pages), prices.unique_facts(pages)
            except Exception as e:
                print("unique prices:", e, file=sys.stderr)
                found = what = None
            self.uniques_ready.emit({"league": league, "when": time.time(), "prices": found, "facts": what})
        threading.Thread(target=load, daemon=True).start()

    def got_uniques(self, got):
        self.asking, old = False, self.unique_prices
        if got["prices"] or not old or old["league"] != got["league"]:
            self.unique_prices = got if got["prices"] else {**got, "when": 0}
            self.unique_facts = got.get("facts") or {}
            self.unique_rows = [sheet.Row(n, f"{base}. " + ". ".join(sheet.plain(t) for t in mods), item=n) for n, (base, mods, _) in self.unique_facts.items()]
        self.draw_vaults()
        self.draw_sheet()
        self.draw_card()

    def vault_row(self, name):
        if not name:
            return "", "", "The item's name could not be read"
        got = self.unique_prices
        if not got or got["league"] != self.cfg["league"] or not self.book:
            return name, "…", "loading the price"
        if not got["prices"]:
            return name, "?", "poe.ninja can't be reached"
        if name not in got["prices"]:
            return name, "?", "no uncorrupted copy for sale"
        low, high, copies = got["prices"][name]
        unit, rate = self.cfg["unit"], self.book.rates[self.cfg["unit"]]
        price = prices.show(low * rate)
        if prices.show(high * rate) != price:
            price += " – " + prices.show(high * rate)
        return name, f"{price} {({'divine': 'div', 'exalted': 'ex', 'chaos': 'chaos'})[unit]}", f"not corrupted · {copies:,} for sale"

    def draw_vaults(self):
        if not (self.vaults and self.console_open and self.rect):
            self.vault_view.hide()
            return
        gx, gy, _, gh = self.rect
        s = reader.scale_for(gh)
        v = self.vault_view
        v.place(gx + 14 * s, gy + 14 * s, v.WIDE * s, v.ROW * s * len(self.vaults))
        v.set([self.vault_row(n) for n in self.vaults], s)
        v.show()

    def start_temple(self):
        if not self.temple:
            import temple
            self.temple = temple.Temple(STORE, self)
            self.temple.answer.connect(self.on_answer)

    def on_slow(self):
        if self.console_open and self.rect and not self.view.plan:
            self.view.set({"state": "looking"}, reader.scale_for(self.rect[3]))
            self.draw_temple()

    def on_answer(self, msg):
        self.slow.stop()
        if self.console_open and self.rect:
            if msg["state"] == "changed":
                self.watch.again = True     # seen once; it counts when a second look agrees
                return
            if msg["state"] != "plan" and self.view.plan and not msg.get("old"):
                return                      # a tooltip or a moving card: the plan still holds
            self.view.set(msg, reader.scale_for(self.rect[3]))
            self.draw_temple()

    def draw_temple(self):
        if not (self.console_open and self.rect and self.cfg["temple"]):
            self.view.hide()
            self.view_bar.hide()
            return
        gx, gy, gw, gh = self.rect
        s = reader.scale_for(gh)
        self.view.place(gx, gy, gw, gh)
        self.view.setVisible(self.shown)
        if (self.view_bar.s, self.view_bar.shown) != (s, self.shown):
            self.view_bar.s, self.view_bar.shown = s, self.shown
            self.view_bar.update()
        self.view_bar.place(gx + gw - 494 * s, gy + 300 * s, 470 * s, 42 * s)
        self.view_bar.show()

    def temple_button(self, what):
        if what == "refresh":
            self.refresh_temple()
        elif what == "planner":
            self.open_planner()
        else:
            self.shown = not self.shown
            self.draw_temple()

    def refresh_temple(self):
        """Forget the proposal and read the console again from nothing."""
        if not (self.console_open and self.rect and self.cfg["temple"]):
            return
        self.shown = True
        self.vaults = []
        self.view.set({"state": "looking"}, reader.scale_for(self.rect[3]))
        if self.temple:
            self.temple.fresh()
        self.watch.fresh = True
        self.draw_temple()
        self.draw_vaults()

    def open_planner(self):
        from PySide6.QtWebEngineWidgets import QWebEngineView
        if self.planner:
            self.planner.raise_()
            self.planner.activateWindow()
            return
        self.start_temple()
        self.idle.stop()
        self.planner = Planner()
        self.planner.setWindowTitle("Temple planner")
        self.planner.setWindowIcon(self.icon())
        web = QWebEngineView(self.planner)
        web.setPage(self.temple.page)
        self.planner.setCentralWidget(web)
        if self.rect:
            x, y, w, h = self.rect
        else:
            x, y, w, h = self.qt.primaryScreen().availableGeometry().getRect()
        pw, ph = min(1400, w - 60), min(1050, h - 100)
        self.planner.setGeometry(x + (w - pw) // 2, y + (h - ph) // 2 + 15, pw, ph)     # 15: its title bar
        self.planner.closed.connect(self.planner_closed)
        self.planner.show()
        self.planner.raise_()
        self.planner.activateWindow()

    # ---------- the cheat sheet ----------
    def cost(self, name, raw=False, times=1):
        """The price of an item as text in the chosen currency (raw: in divines), or None."""
        worth = self.book.divine.get(name) if self.book else None
        if worth is None and self.unique_prices and self.unique_prices["league"] == self.cfg["league"]:
            worth = ((self.unique_prices["prices"] or {}).get(name) or [None])[0]
        if worth is None or not self.book:
            return None
        if raw:
            return worth * times
        value, unit = prices.readable(worth * times, self.cfg["unit"], self.book.rates)
        return f"{prices.show(value)} {SHORT[unit]}"

    def flip(self, what):
        self.cfg[what] = not self.cfg[what]
        self.save()
        self.build_menu()
        self.draw_sheet_button()

    def set_sheet_key(self, key):
        self.cfg["sheet_key"] = key
        self.save()
        self.build_menu()
        self.keys.pick(key)

    def draw_sheet_button(self):
        b = self.sheet_button
        if not self.rect or not self.cfg["sheet_tab"]:
            b.hide()
            return
        gx, gy, _, gh = self.rect
        s = sheet_view.scale(gh)
        b.place(gx, gy + gh * .42, b.WIDE * s, b.TALL * s)
        b.show()

    def open_sheet(self):
        """Makes the window the first time; later it only comes back."""
        w = self.sheet_window
        if not w:
            self.sheet_window = w = sheet_view.SheetWindow(self.sheet)
            w.setWindowTitle("Cheat sheet")
            w.price, w.live, w.extra = self.cost, self.live_rows, lambda: self.unique_rows
            w.copied.connect(self.copy)
            w.marked.connect(self.change_mark)
            w.moved.connect(self.sheet_moved)
            w.left.connect(lambda: QTimer.singleShot(300, self.leave_sheet))
            QShortcut(QKeySequence("Ctrl+Alt+G"), w, w.close)
            QShortcut(QKeySequence("Ctrl+Alt+F"), w, w.type)
        self.refresh_uniques()
        if w.isVisible():
            return w
        self.over_game = self.rect is not None
        area = self.rect or self.qt.primaryScreen().availableGeometry().getRect()
        x, y, gw, gh = area
        s = sheet_view.scale(gh)
        w.style(s)
        at = self.cfg["sheet_at"]           # where the player left it, as parts of the game's picture
        wide, tall = w.SIZE[0] * s, w.SIZE[1] * s
        if at:
            wide, tall = max(w.minimumWidth(), min(at[2], 1) * gw), max(w.minimumHeight(), min(at[3], 1) * gh)
            w.place(x + min(max(at[0], 0), 1 - wide / gw) * gw, y + min(max(at[1], 0), 1 - tall / gh) * gh, wide, tall)
        else:
            w.place(x + (gw - wide) / 2, y + (gh - tall) * .4, wide, tall)
        w.go(self.sheet.page_for(self.place.code, self.panel()), remember=False)
        w.back = []
        self.sheet_foot()
        w.show()
        w.raise_()
        return w

    def panel(self):
        """What is open in the game right now, for picking the page."""
        return "temple" if self.console_open else self.state["tab"] if self.state else None

    def toggle_sheet(self):
        if self.sheet_window and self.sheet_window.isVisible():
            self.sheet_window.close()
        else:
            self.open_sheet()

    def find_in_sheet(self):
        self.open_sheet().type()

    def leave_sheet(self):
        """The game is not in front any more. Reading the sheet is fine; another program is not."""
        w = self.sheet_window
        if self.rect is None and self.over_game and w and w.isVisible() and not w.isActiveWindow():
            self.sheet_back = True
            w.hide()
        if self.rect is None and not (w and w.isActiveWindow()):
            self.card.hide()

    def sheet_moved(self, g):
        if self.rect:
            x, y, w, h = self.rect
        else:
            x, y, w, h = self.qt.primaryScreen().availableGeometry().getRect()
        self.cfg["sheet_at"] = [(g.x() - x) / w, (g.y() - y) / h, g.width() / w, g.height() / h]
        self.save()

    def draw_sheet(self):
        if self.sheet_window and self.sheet_window.isVisible():
            self.sheet_foot()
            self.sheet_window.fill(True)

    def sheet_foot(self):
        w, facts = self.sheet_window, self.sheet.facts
        game = self.place.version
        old = bool(game) and game != facts["patch"]
        note, stale = self.price_note(0)
        w.foot_warn = old or stale
        w.foot = (f"The game is now {game}; these facts are from {facts['patch']}. Look for an update in the tray menu." if old
                  else f"Facts from Path of Exile 2 {facts['patch']} · {note}")

    def live_rows(self, page):
        """The rows of the pages that depend on the moment, or None for the others."""
        if page.id == "start":
            me = self.character() if self.place.code else None
            return sheet.start_rows(self.sheet, self.place.code, self.place.level, me, self.bonuses_here(me))
        if page.id == "worth":
            return sheet.worth_rows(self.sheet, self.book) if self.book else [sheet.Row("No prices yet", self.price_note(0)[0])]
        return self.sheet.search_rows() if page.id == "search" else None

    def bonuses_here(self, me):
        """[(state, name, reward)] of the permanent bonuses in this area."""
        have = history.points(me) if me else {}
        seen = self.cfg.get("seen", {}).get(me.name, {}) if me else {}
        return [({"done": "done", "open": "open"}.get(have.get(b["name"]) or seen.get(b["name"])) or "", b["name"], b["reward"])
                for rows in mapreader.table()["acts"].values() for b in rows if b["zone"] == self.place.code]

    def change_mark(self, mod):
        self.sheet.next_mark(mod)
        self.cfg["marks"] = self.sheet.marks
        self.save()
        self.sheet_window.fill(True)

    def copy(self, text):
        self.qt.clipboard().setText(text)

    # ---------- the area the player walks into ----------
    def follow_player(self):
        if not self.place.read() or not self.rect:
            return
        if self.sheet_window and self.sheet_window.isVisible() and self.sheet_window.page.id == "start" and not self.sheet_window.find.text():
            self.sheet_window.fill()
        text = self.area_notice() if self.cfg["areas"] else None
        if text:
            gx, gy, gw, gh = self.rect
            w, h = self.notice.tell(*text, sheet_view.scale(gh))
            self.notice.place(gx + (gw - w) / 2, gy + gh * .12, w, h)
            self.notice.show()

    def area_notice(self):
        """(title, text) worth telling about this area, or None."""
        code = self.place.code
        area = self.sheet.area(code)
        if not area or history.SAFE.search(code) or code.startswith("MapHideout"):
            return None
        name, _, act, bosses = area
        told = [f"{n}: {reward}" for state, n, reward in self.bonuses_here(self.character()) if state != "done"]
        if act < 7:
            told += [f"{r.title.lower()}: {r.text.split(': ')[-1]}" for r in sheet.start_rows(self.sheet, code, self.place.level) if r.title == "Supplies"]
        elif bosses:
            told.append(("Boss: " if len(bosses) == 1 else "Bosses: ") + " and ".join(bosses[:2]))
        return (f"{name} · level {self.place.level}", " · ".join(told)) if told else None

    # ---------- an item copied with Ctrl+C ----------
    def on_copied(self):
        """Looks only while the game is in front, and only at a text that begins like an item."""
        if self.rect and self.cfg["copied"] and not self.qt.clipboard().ownsClipboard():
            QTimer.singleShot(40, self.check_copied)

    def check_copied(self):
        text = self.qt.clipboard().text() if self.rect else ""
        if not itemcheck.START.match(text):
            return
        try:
            self.checked = self.judge.item(text)
        except Exception as e:      # a kind of item nobody has seen yet must not stop the overlay
            print("copied item:", type(e).__name__, e, file=sys.stderr)
            self.checked = None
        if self.checked:
            self.refresh_uniques()
            self.card.hide()
            self.draw_card(True)

    def draw_card(self, new=False):
        it, c = self.checked, self.card
        if not it or not self.rect or not (new or c.isVisible()):
            return
        (title, below, big, tag), lines = self.judge.card(it, lambda n, times=1: self.cost(n, times=times), self.unique_facts.get(it.name),
                                                        sorted((n for n, f in self.unique_facts.items() if f[0] == it.base), key=lambda n: -(self.cost(n, True) or 0)))
        if it.rarity == "Unique" and self.asking and not self.unique_prices:
            big = "Loading the price…"
        s = sheet_view.scale(self.rect[3])
        tall = c.set((title, below, big, TAGS.get(tag, GOLD)), lines, [("Similar on the trade site", "trade"), ("Open the cheat sheet", "sheet")], s)
        gx, gy, gw, gh = self.rect
        # in the middle, between the panels on both sides, away from the mouse and the game's own box
        x = screen.cursor()[0] - gx
        left = gw * .5 - c.WIDE * s / 2 if gw > gh * 1.7 else 14 * s if x > gw / 2 else gw - c.WIDE * s - 14 * s
        c.place(gx + left, gy + 70 * s, c.WIDE * s, min(tall, gh - 90 * s))
        c.show()

    def card_button(self, what):
        it = self.checked
        self.card.hide()
        if what == "trade" and it:
            QDesktopServices.openUrl(QUrl.fromEncoded(self.judge.trade_link(it, self.cfg["league"]).encode()))
        elif what == "sheet" and it:
            w = self.open_sheet()
            if it.cls == "Waystones":
                w.go("waystones")
            elif it.cls == "Tablet":
                w.go("tablets")
            elif it.base in self.sheet.facts["affixes"]["bases"] and it.rarity != "Unique":
                w.go(f"pool:{self.sheet.facts['affixes']['bases'][it.base][0]}")
            else:
                w.find.setText(it.name if it.rarity == "Unique" else it.base)
                w.fill()

    def beside_game(self, window, w, h):
        """A second screen keeps a window off the game."""
        here = self.qt.primaryScreen()
        if self.rect:
            here = self.qt.screenAt(QCursor.pos()) or here
        other = next((sc for sc in self.qt.screens() if sc is not here), here)
        a = other.availableGeometry()
        w, h = min(w, a.width() - 60), min(h, a.height() - 60)
        window.setGeometry(a.x() + (a.width() - w) // 2, a.y() + (a.height() - h) // 2, w, h)

    def planner_closed(self):
        web = self.planner.centralWidget()
        web.setPage(None)
        self.planner.deleteLater()
        self.planner = None
        self.watch.again = True     # show what was changed in the planner
        if not self.console_open:
            self.idle.start()

    def drop_temple(self):
        """The solver page costs memory; let it go when the console has been closed a while."""
        if self.temple and not self.planner and not self.console_open:
            self.temple.close()
            self.temple = None

    def quit(self):
        self.track_flush()
        self.keys.claim(False)
        self.watch.stop()
        self.tray.hide()
        self.qt.quit()


def main():
    import temple
    temple.register_scheme()
    qt = QApplication(sys.argv)
    qt.setApplicationName("PoE2 Stash Overlay")
    qt.setQuitOnLastWindowClosed(False)
    STORE.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(STORE / "running.lock"))
    if not lock.tryLock(100):
        return 0        # already running
    if sys.stderr is None:      # started without a console window
        sys.stderr = sys.stdout = open(STORE / "log.txt", "w", encoding="utf-8", buffering=1)
    app = App(qt)
    code = qt.exec()
    restart = app.restart
    del app
    if restart:
        lock.unlock()
        subprocess.Popen([sys.executable, str(update.ROOT / "start.py")], cwd=update.ROOT)
    return code


if __name__ == "__main__":
    sys.exit(main())
