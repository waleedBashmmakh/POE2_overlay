"""Remembers what was in each stash tab, so the value can be followed over time.

Kept in one file on this PC (tracker.json). Only item names, amounts and values; no pictures.
"""
import json
import os
import time
from pathlib import Path

SESSION_GAP = 6 * 3600      # this long without a stash starts a new session
MERGE = 60                  # changes within a minute make one point on the chart
FULL = 7 * 24 * 3600        # after a week one point per hour is enough


def contents(state, before=None):
    """What a tab holds as {item name: amount}, or None while part of it was never seen."""
    if state["unseen"]:
        return None
    held, unread = {}, set()
    for name, count in state["items"].values():
        if name is None:
            continue
        if count is None:
            unread.add(name)
        else:
            held[name] = held.get(name, 0) + count
    for name in unread:         # stored, but the number could not be read: keep the last one known
        if (before or {}).get(name, 0) > held.get(name, 0):
            held[name] = before[name]
    return {n: c for n, c in held.items() if c}


class Tracker:
    def __init__(self, path: Path):
        self.path = path
        self.leagues = {}
        self.price = {}         # item name -> divines; the last price known, if a page is missing today
        self.rates = None
        self.price_league = None
        try:
            got = json.loads(path.read_text(encoding="utf-8"))["leagues"]
            for d in got.values():
                d["tabs"], d["base"], d["since"], d["points"]       # all there?
            self.leagues = got
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            try:                # never write over a history that could not be read
                path.replace(path.with_name(f"tracker-unreadable-{int(time.time())}.json"))
            except OSError:
                pass

    def save(self):
        part = self.path.with_suffix(".part")
        part.write_text(json.dumps({"leagues": self.leagues}, separators=(",", ":")), encoding="utf-8")
        os.replace(part, self.path)

    def set_book(self, book):
        if book.league != self.price_league:
            self.price, self.price_league = {}, book.league
        self.price.update(book.divine)
        self.rates = dict(book.rates)

    def league(self, name):
        return self.leagues.get(name) or {"tabs": {}, "base": {}, "since": None, "points": []}

    # ---------- writing ----------
    def record(self, league, tab, items, now=None):
        """Stores what a tab holds now. True if anything changed."""
        now = now or time.time()
        d = self.leagues.setdefault(league, self.league(league))
        last = max((t["when"] for t in d["tabs"].values()), default=0)
        if d["since"] is None or now - last > SESSION_GAP:
            self._begin(d, now)
        old = d["tabs"].get(tab)
        d["tabs"][tab] = {"items": items, "when": now}
        d["base"].setdefault(tab, items)        # a tab seen for the first time is not a gain
        changed = old is None or old["items"] != items
        if changed or now - (d["points"][-1][0] if d["points"] else 0) > 3600:
            self._point(league, d, now)
        self.save()
        return changed

    def new_session(self, league, now=None):
        if league in self.leagues:
            self._begin(self.leagues[league], now or time.time())
            self.save()

    def clear(self, league):
        if self.leagues.pop(league, None):
            self.save()

    @staticmethod
    def _begin(d, now):
        d["since"] = now
        d["base"] = {tab: t["items"] for tab, t in d["tabs"].items()}

    def _point(self, league, d, now):
        if not self.rates or self.price_league != league:
            return
        values = {tab: round(self.worth(t["items"]), 5) for tab, t in d["tabs"].items()}
        point = [round(now), values, self.rates["exalted"], self.rates["chaos"]]
        pts = d["points"]
        if len(pts) > 1 and now - pts[-1][0] < MERGE:
            pts.pop()
        pts.append(point)
        kept = []
        for p in pts:
            if kept and now - p[0] > FULL and p[0] // 3600 == kept[-1][0] // 3600:
                kept.pop()
            kept.append(p)
        d["points"] = kept

    # ---------- reading ----------
    def worth(self, items):
        """In divines; items without a price count for nothing."""
        return sum(self.price.get(n, 0) * c for n, c in items.items())

    def tabs(self, league):
        """[(tab, divines, when it was last seen)], most valuable first."""
        rows = [(tab, self.worth(t["items"]), t["when"]) for tab, t in self.league(league)["tabs"].items()]
        return sorted(rows, key=lambda r: -r[1])

    def total(self, league):
        return sum(r[1] for r in self.tabs(league))

    def everything(self, league):
        """All tabs in one list: [(item, amount, divines or None, [tabs])], most valuable first."""
        found = {}
        for tab, t in self.league(league)["tabs"].items():
            for n, c in t["items"].items():
                amount, tabs = found.get(n, (0, []))
                found[n] = (amount + c, tabs + [tab])
        rows = [(n, c, self.price[n] * c if n in self.price else None, tabs) for n, (c, tabs) in found.items()]
        return sorted(rows, key=lambda r: (-(r[2] or 0), r[0]))

    def changes(self, league):
        """What came in and went out this session: [(item, amount, divines or None)], biggest first."""
        d = self.league(league)
        diff = {}
        for sign, tabs in ((1, {k: t["items"] for k, t in d["tabs"].items()}), (-1, d["base"])):
            for items in tabs.values():
                for n, c in items.items():
                    diff[n] = diff.get(n, 0) + sign * c
        rows = [(n, c, self.price[n] * c if n in self.price else None) for n, c in diff.items() if c]
        return sorted(rows, key=lambda r: -abs(r[2] or 0))

    def gain(self, league):
        """This session's items at today's prices, so a price that moves is not a gain."""
        return sum(r[2] or 0 for r in self.changes(league))

    def line(self, league, unit, since=0):
        """The total over time as [(time, value)]. Until a tab was first opened its first value stands in."""
        pts = self.league(league)["points"]
        values = {}
        for p in reversed(pts):
            values.update(p[1])
        out = []
        for t, now, ex, chaos in pts:
            values.update(now)
            out.append((t, sum(values.values()) * {"divine": 1, "exalted": ex, "chaos": chaos}[unit]))
        inside = [p for p in out if p[0] >= since]
        before = [p for p in out if p[0] < since]
        return ([(since, before[-1][1])] if before else []) + inside
