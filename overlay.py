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
                           QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon, QWidget

import prices
import reader
import screen
import update
from watcher import Watcher

HERE = Path(__file__).parent
STORE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "poe2-stash-overlay"
GOLD, TEXT, DIM = QColor("#f0c36d"), QColor("#efe6d6"), QColor("#a99f8e")
WARN, PANEL, EDGE = QColor("#e58a5b"), QColor(14, 12, 11, 236), QColor(150, 118, 66)
UNIT_COLOR = {"divine": QColor("#f0d9a0"), "exalted": QColor("#e8bd62"), "chaos": QColor("#d9c08a")}
SHORT = {"divine": "div", "exalted": "ex", "chaos": "c"}
FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)


def font(px, bold=False):
    f = QFont("Segoe UI")
    f.setPixelSize(max(9, round(px)))
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return f


class Glass(QWidget):
    """A see-through window that never takes focus and stays out of our own pictures."""

    def __init__(self, clickable):
        flags = FLAGS if clickable else FLAGS | Qt.WindowType.WindowTransparentForInput
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    def showEvent(self, e):
        screen.hide_from_capture(self.winId())
        super().showEvent(e)

    def place(self, x, y, w, h):
        self.setGeometry(round(x), round(y), round(w), round(h))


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


class Labels(Glass):
    """The value of the stack and of one piece, on every slot."""

    def __init__(self):
        super().__init__(False)
        self.state, self.rows, self.drawn = None, {}, None

    def set(self, state, rows):
        new = (state["slots"], state["origin"], state["clear"], rows)
        if new != self.drawn:       # repaint for a change, not for every look
            self.drawn, self.state, self.rows = new, state, rows
            self.update()

    def paintEvent(self, _):
        if self.state:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.draw(p)

    def draw(self, p):
        st, s = self.state, self.state["scale"]
        big, small = font(19 * s, True), font(15.5 * s)
        for i, (name, count, each, stack) in self.rows.items():
            if each is None or stack is None or not st["clear"][i]:
                continue
            x, y, w, h = reader.slot_rect(st["slots"][i], st["origin"], s)
            m, tall = 3 * s, 35 * s
            box = QRectF(x + m, y + h - tall - m, w - 2 * m, tall)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(8, 7, 9, 205))
            p.drawRoundedRect(box, 3 * s, 3 * s)
            top = QRectF(box.x(), box.y() + 0.5 * s, box.width(), 19 * s)
            low = QRectF(box.x(), box.y() + 18 * s, box.width(), 16 * s)
            self._fit(p, top, prices.show(stack), big, GOLD)
            self._fit(p, low, "1 = " + prices.show(each), small, DIM)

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
        self.partial, self.drawn = False, None
        self.zones = []
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def set(self, s, unit, total, note, item, stale, partial=False):
        new = (s, unit, total, note, item, stale, partial)
        if new != self.drawn:
            self.drawn = new
            self.s, self.unit, self.total, self.note, self.item, self.stale, self.partial = new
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
        x = self._text(p, x, h, "Total", font(18 * s), DIM) + 8 * s
        amount = ("≥ " if self.partial else "") + prices.show(self.total)
        x = self._text(p, x, h, amount, font(26 * s, True), WARN if self.partial or self.stale else GOLD) + 5 * s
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
            out.append((f"{'✓' if done else st['n']}  {st['name']}  →  {st['at']}", DIM if done else TEXT))
        if not out and not m["notes"]:
            out = [("Nothing worth placing this turn", TEXT)]
        out += [(n, DIM) for n in m["notes"]]
        if m["later"]:
            need = {}
            for st in m["later"]:
                need[st["name"]] = need.get(st["name"], 0) + 1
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
    """Two small buttons under the proposal list."""
    pressed = Signal(str)

    def __init__(self):
        super().__init__(True)
        self.s, self.shown = 0.9, True

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        half = self.width() / 2
        for n, text in enumerate(("Open planner", "Hide" if self.shown else "Show")):
            p.setPen(QPen(EDGE, 1))
            p.setBrush(PANEL)
            box = QRectF(n * half + 2, 1, half - 4, self.height() - 2)
            p.drawRoundedRect(box, 5 * self.s, 5 * self.s)
            p.setPen(TEXT)
            p.setFont(font(18 * self.s))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def mousePressEvent(self, e):
        self.pressed.emit("planner" if e.position().x() < self.width() / 2 else "toggle")


class Planner(QMainWindow):
    closed = Signal()

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)


class HotKeys(QObject, QAbstractNativeEventFilter):
    """Ctrl+Alt shortcuts, claimed only while the game is in front."""
    hit = Signal(str)
    KEYS = {1: ("U", "unit"), 2: ("H", "labels"), 3: ("T", "planner")}

    def __init__(self):
        QObject.__init__(self)
        QAbstractNativeEventFilter.__init__(self)
        self.on = False

    def claim(self, on):
        if on == self.on:
            return
        self.on = on
        for n, (key, _) in self.KEYS.items():
            if on:
                screen.user.RegisterHotKey(None, n, 0x0001 | 0x0002 | 0x4000, ord(key))
            else:
                screen.user.UnregisterHotKey(None, n)

    def nativeEventFilter(self, kind, message):
        if kind == b"windows_generic_MSG":
            msg = screen.W.MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam in self.KEYS and not msg.hWnd:
                self.hit.emit(self.KEYS[msg.wParam][1])
                return True, 0
        return False, 0


class App(QObject):
    book_ready = Signal(object)
    leagues_ready = Signal(object)
    update_seen = Signal(object, str)       # the newer version or None, what went wrong
    update_loaded = Signal(object, str)     # True: ready, False: needs the full package

    def __init__(self, qt):
        super().__init__()
        self.qt = qt
        STORE.mkdir(parents=True, exist_ok=True)
        self.cfg = {"unit": "divine", "labels": True, "league": None, "temple": True, "updates": True}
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
        self.labels, self.bar = Labels(), Bar()
        self.view, self.view_bar = TempleView(), TempleBar()
        self.temple = self.planner = None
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
        add("Prices on the slots\tCtrl+Alt+H", lambda: self.hotkey("labels"), self.cfg["labels"])
        add("Temple proposals", self.toggle_temple, self.cfg["temple"])
        add("Temple planner\tCtrl+Alt+T", self.open_planner)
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

    def hotkey(self, what):
        if what == "unit":
            self.set_unit(prices.UNITS[(prices.UNITS.index(self.cfg["unit"]) + 1) % 3])
        elif what == "labels":
            self.cfg["labels"] = not self.cfg["labels"]
            self.save()
            self.build_menu()
            self.draw_stash()
        else:
            self.open_planner()

    def set_unit(self, unit):
        self.cfg["unit"] = unit
        self.save()
        self.build_menu()
        self.draw_stash()

    def set_league(self, name):
        if name not in self.leagues or name == self.cfg["league"]:
            return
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
            self.cfg["league"] = names[0]
            self.save()
        self.build_menu()

    def got_book(self, book):
        self.fetching = False
        self.failed = book is None or time.time() - book.when > 120
        if book and book.league == self.cfg["league"] and (not self.book or book.when >= self.book.when):
            self.book = book
        self.draw_stash()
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
        if rect is None:
            for w in (self.labels, self.bar, self.view, self.view_bar):
                w.hide()
        else:
            self.refresh_prices()

    def on_stash(self, state):
        self.state = state
        self.draw_stash()

    def draw_stash(self):
        st = self.state
        if not st or not self.rect:
            self.labels.hide()
            self.bar.hide()
            return
        gx, gy, gw, gh = self.rect
        s, unit = st["scale"], self.cfg["unit"]
        rows, total, unknown = valued(st, self.book, unit)
        pw, ph = reader.panel_size(gh)
        if self.cfg["labels"]:
            self.labels.place(gx, gy, pw, ph)
            self.labels.set(st, rows)
            if not self.labels.isVisible():
                self.labels.show()
        else:
            self.labels.hide()
        bottom = st["origin"][1] - reader.ORIGIN[1] * s + 1130 * s
        lowest = max(st["origin"][1] + (sl["y"] + sl["h"]) * s for sl in st["slots"] if not sl.get("opt"))
        self.bar.place(gx + 40 * s, gy + max(bottom, lowest + 6 * s), 916 * s, 38 * s)
        note, stale = self.price_note(unknown)
        if st["unseen"] and self.book:
            note, stale = f"{st['unseen']} slots still covered · " + note, True
        # the slots already say it all; the item under the mouse is only named when they are off
        item = None if self.cfg["labels"] else rows.get(st["hover"])
        self.bar.set(s, unit, total, note, item, stale, bool(st["unseen"] or unknown))
        if not self.bar.isVisible():
            self.bar.show()

    # ---------- the temple ----------
    def on_console_open(self, is_open):
        self.console_open = is_open
        if is_open:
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
            if msg["state"] != "plan" and self.view.plan:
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
        if what == "planner":
            self.open_planner()
        else:
            self.shown = not self.shown
            self.draw_temple()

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
        # a second screen keeps it off the game
        here = self.qt.primaryScreen()
        if self.rect:
            here = self.qt.screenAt(QCursor.pos()) or here
        other = next((sc for sc in self.qt.screens() if sc is not here), here)
        a = other.availableGeometry()
        w, h = min(1400, a.width() - 60), min(1050, a.height() - 60)
        self.planner.setGeometry(a.x() + (a.width() - w) // 2, a.y() + (a.height() - h) // 2, w, h)
        self.planner.closed.connect(self.planner_closed)
        self.planner.show()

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
