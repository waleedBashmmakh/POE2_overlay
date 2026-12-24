"""Background loop: looks at the game a few times a second and reports what is open."""
import sys
import time
import traceback

import numpy as np
from PySide6.QtCore import QThread, Signal

import reader
import screen


def luma(a):
    return a.astype(np.float32) @ np.array([0.3, 0.6, 0.1], np.float32)


class StashReader:
    """Keeps what was read from the open tab between looks."""

    def __init__(self):
        self.tab = None         # (layout, origin)
        self.items = {}         # slot index -> (name, count)
        self.misses = 0         # looks in a row that did not match any tab
        self.known = set()      # slots seen at least once without a tooltip on them
        self.doubt = {}         # slot index -> a new reading that still has to repeat itself
        self.was_clear = None

    def look(self, rgb, s, cursor=None):
        """rgb: the stash panel. Returns the state to show, or None when no known tab is open."""
        g = reader.grey(rgb)
        if self.tab:
            slots = self.tab[0]["slots"]
            clear = reader.slots_in_view(g, slots, self.tab[1], s)
            fixed = np.array([not sl.get("opt") for sl in slots])
            share = clear[fixed].mean() if fixed.any() else clear.mean()
        # a tooltip hides part of a tab; a different tab matches far better than the old one
        if not self.tab or share < 0.93:
            found = reader.find_tab(g, s)
            if found and (not self.tab or found[0] is not self.tab[0] or found[1] != self.tab[1]):
                self.tab, self.items, self.known = found, {}, set()
                self.doubt, self.was_clear = {}, None
            self.misses = 0 if found else self.misses + 1
            # one covered by a tooltip matches again soon; one that was closed or switched does not
            if not found and (not self.tab or share < 0.35 or self.misses > 12):
                self.tab, self.items, self.known = None, {}, set()
                self.doubt, self.was_clear = {}, None
                return None
            slots = self.tab[0]["slots"]
            clear = reader.slots_in_view(g, slots, self.tab[1], s)
        else:
            self.misses = 0
        layout, origin = self.tab
        hover = None
        for i, sl in enumerate(layout["slots"]):
            x, y, w, h = reader.slot_rect(sl, origin, s)
            if cursor and x <= cursor[0] < x + w and y <= cursor[1] < y + h:
                hover = i
                if i in self.items:
                    continue    # the pointer covers the digits; read it once the mouse has moved on
            elif not clear[i] and i in self.items:
                continue        # covered: keep what we knew
            elif not clear[i] and not sl.get("opt"):
                continue
            self.known.add(i)
            got = reader.read_slot(rgb, g, sl, origin, s)
            if i not in self.items:
                if got is not None:
                    self.items[i] = got
                continue
            if got == self.items[i] or (got is not None and got[1] is None):
                self.doubt.pop(i, None)
            elif i in self.doubt and self.doubt[i] == got:
                del self.doubt[i]
                if got is None:
                    del self.items[i]
                else:
                    self.items[i] = got
            else:
                self.doubt[i] = got
        # hide at once under a tooltip, come back only when it is really gone
        shown = clear if self.was_clear is None else clear & self.was_clear
        self.was_clear = clear
        unseen = sum(i not in self.known for i, sl in enumerate(layout["slots"]) if not sl.get("opt"))
        return {"tab": layout["tab"], "slots": layout["slots"], "origin": origin, "scale": s,
                "items": dict(self.items), "clear": shown.tolist(), "hover": hover, "unseen": unseen}


class Watcher(QThread):
    game = Signal(object)       # game rectangle, or None when the game is not in front
    stash = Signal(object)      # StashReader state, or None
    console = Signal(object)    # (rgb picture, rect) of a Temple Console that changed and settled
    console_open = Signal(bool)

    def __init__(self):
        super().__init__()
        self.running = True
        self.want_console = True
        self.again = False      # set from outside: look at the console once more

    def stop(self):
        self.running = False
        self.wait(3000)

    def run(self):
        while self.running:
            try:
                self._watch()
            except Exception:       # never leave old prices on screen because of one bad look
                traceback.print_exc(file=sys.stderr)
                self.stash.emit(None)
                self.console_open.emit(False)
                time.sleep(2)

    def _watch(self):
        stash, rect, last_stash, was_open = StashReader(), None, None, False
        seen = settled = None
        sent = 0.0
        while self.running:
            began = time.perf_counter()
            now = screen.game_rect()
            if now != rect:
                rect = now
                stash = StashReader()
                self.game.emit(rect)
            if rect is None:
                if last_stash is not None:
                    last_stash = None
                    self.stash.emit(None)
                if was_open:
                    was_open = False
                    self.console_open.emit(False)
                seen = settled = None
                time.sleep(0.5)
                continue
            gx, gy, gw, gh = rect
            s = reader.scale_for(gh)

            state = None
            # once a tab is open, its slots tell when it closes; the title alone can flicker
            if last_stash is not None or self._title("stash", "Stash", rect, s, 0.5) or self._title("stash", "Guild Stash", rect, s, 0.5):
                pw, ph = reader.panel_size(gh)
                rgb = screen.grab(gx, gy, min(pw, gw), min(ph, gh))
                if rgb is not None:
                    cx, cy = screen.cursor()
                    state = stash.look(rgb, s, (cx - gx, cy - gy))
            if state is None:
                stash = StashReader()
            if state != last_stash:
                last_stash = state
                self.stash.emit(state)

            is_open = state is None and self._title("temple", "Temple Console", rect, s, 0.2 if was_open else 0.35)
            if is_open != was_open:
                was_open = is_open
                self.console_open.emit(is_open)
                seen = settled = None
            if is_open and self.want_console:
                # only the board and the cards matter; skip the globes and the skill bar
                rgb = screen.grab(gx, gy, gw, gh)
                if rgb is not None:
                    small = luma(rgb[int(gh * .06):int(gh * .80):8, ::8])
                    if seen is None or np.abs(small - seen).max() > 26:
                        pass                        # still moving
                    elif began - sent < 1.5:
                        pass                        # a moment ago; soon enough next time round
                    elif self.again or settled is None or (np.abs(small - settled) > 26).sum() > 3:
                        settled, sent, self.again = small, began, False
                        self.console.emit((rgb, rect))
                    seen = small
            # a calm pace: about 4 looks a second with a panel open, 2 otherwise
            pause = 0.22 if state or is_open else 0.45
            time.sleep(max(0.05, pause - (time.perf_counter() - began)))

    @staticmethod
    def _title(where, text, rect, s, needed):
        gx, gy, gw, gh = rect
        x, y, w, h = reader.title_box(where, gw, s)
        a = screen.grab(gx + x, gy + y, w, h)
        return a is not None and reader.title_score(luma(a), text, s) >= needed
