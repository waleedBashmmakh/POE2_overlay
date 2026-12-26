"""Reads the game's own log file (logs/Client.txt) to see which passive points you already have.

The game writes a line for every area you enter, every level and every passive point. Only those
three kinds of line are looked at; chat is skipped and nothing of the file is kept or sent.
Permanent buffs are not in the log, but a buff in an area you never entered is surely missing.
"""
import re
import winreg
from pathlib import Path

from mapreader import table

AREA = re.compile(rb'Generating level (\d+) area "([^"]+)"')
SAID = re.compile(rb"\] : (?:(\S+) \([^)]+\) is now level (\d+)|You have received (2|a) Passive Skill Points?\.)\s*$")
SAFE = re.compile("^Hideout|_[Tt]own")      # their level says nothing about who is there
FAR = 12        # an area this many levels above a character is not being played by it


def log_file():
    """Where the game writes its log, or None."""
    roots = [Path("C:/Program Files (x86)/Grinding Gear Games/Path of Exile 2")]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = Path(winreg.QueryValueEx(k, "SteamPath")[0])
        libraries = re.findall(r'"path"\s+"([^"]+)"', (steam / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8"))
        roots += [Path(p.replace("\\\\", "\\")) / "steamapps/common/Path of Exile 2" for p in [str(steam), *libraries]]
    except OSError:
        pass
    logs = [r / "logs/Client.txt" for r in roots]
    logs = [p for p in logs if p.is_file()]
    return max(logs, key=lambda p: p.stat().st_mtime, default=None)


class Character:
    def __init__(self):
        self.name, self.level = None, 1
        self.zones = {}         # area -> how many points had come in when it was first entered
        self.points = []        # (area, 2 or 1)


class Place:
    """The area the player is in and the version of the game, from the end of the log."""
    LINE = re.compile(rb'Generating level (\d+) area "([^"]+)"')
    GAME = re.compile(rb"poe2_production/tags/([\w.]+)")

    def __init__(self, path=None):
        self.path, self.at = path, 0
        self.code, self.level, self.version = None, 0, None

    def read(self):
        """True if the player went somewhere since the last time."""
        if not self.path:
            whole = log_file()
            if not whole:
                return False
            new = whole.with_name("LatestClient.txt")       # only this session, so it is short
            self.path = new if new.is_file() else whole
            self.at = max(0, self.path.stat().st_size - 4_000_000)
        try:
            if self.path.stat().st_size < self.at:          # a new session began
                self.at = 0
            with open(self.path, "rb") as f:
                f.seek(self.at)
                got = f.read()
        except OSError:
            return False
        got = got[:got.rfind(b"\n") + 1]
        self.at += len(got)
        if tag := self.GAME.findall(got):
            self.version = tag[-1].decode()
        if not (went := self.LINE.findall(got)):
            return False
        self.level, self.code = int(went[-1][0]), went[-1][1].decode("ascii", "replace")
        return True


class History:
    """Follows the log; read() takes only what is new since the last time."""

    def __init__(self, path=None):
        self.path, self.at, self.zone = path, 0, None
        self.mine, self.now = [], None

    def read(self):
        """True if anything about the characters changed."""
        self.path = self.path or log_file()
        if not self.path:
            return False
        changed = False
        with open(self.path, "rb") as f:
            if self.path.stat().st_size < self.at:      # the file was emptied: begin again
                self.at, self.zone, self.mine, self.now = 0, None, [], None
            f.seek(self.at)
            for line in f:
                if not line.endswith(b"\n"):
                    break                               # still being written
                self.at += len(line)
                changed |= self._line(line)
        return changed

    def _line(self, line):
        m = AREA.search(line)
        if m:
            level, self.zone = int(m[1]), m[2].decode("ascii", "replace")
            if self.zone == "G1_1" and level == 1:
                self.now = Character()                  # gets its name with level 2
            elif self.now and self.now.name and level > self.now.level + FAR and not SAFE.search(self.zone):
                fit = [c for c in self.mine if c.level + FAR >= level]
                self.now = fit[-1] if fit else self.now
            if self.now:
                self.now.zones.setdefault(self.zone, len(self.now.points))
            return True
        m = SAID.search(line)
        if not m:
            return False
        if m[1]:
            who, level = m[1].decode("utf-8", "replace"), int(m[2])
            known = next((c for c in self.mine if c.name == who), None)
            if known:
                self.now = known
                self.mine.remove(known)                 # the one played last stands last
                self.mine.append(known)
            elif self.now and not self.now.name and level == 2:
                self.now.name = who
                self.mine.append(self.now)
            else:
                return False                            # somebody else in the party
            self.now.level = level
        elif self.now:
            self.now.points.append((self.zone or "", 2 if m[3] == b"2" else 1))
        return True


def points(c):
    """{bonus name: "done", "open" or "one"} for every bonus that gives passive points."""
    acts = table()["acts"]
    todo = {b["name"]: (act, b["zone"]) for act, rows in acts.items() for b in rows if b["reward"] == "2 passive points"}
    state, left = {}, []
    for n, (zone, size) in enumerate(c.points):         # taken where it was found
        if size == 2:
            name = next((k for k, (_, z) in todo.items() if z == zone and k not in state), None)
            if name:
                state[name] = "done"
            else:
                left.append((n, zone))

    def could(name, n):
        return name not in state and c.zones.get(todo[name][1], n + 1) <= n
    # books can also be used later, in town: they fit an area of that act entered before
    for wide in (False, True):
        groups = {}
        for n, zone in left:
            groups.setdefault(None if wide else zone[:2], []).append((n, zone))
        left = []
        for key, events in groups.items():
            fit = {k for k in todo for n, _ in events if could(k, n) and (wide or f"G{todo[k][0]}" == key)}
            if fit and len(fit) <= len(events):
                state.update(dict.fromkeys(fit, "done"))
                events = events[len(fit):]
            elif wide:
                state.update(dict.fromkeys(fit, "one"))
                events = []
            left += events
    single = [zone for zone, size in c.points if size == 1]
    state["The fish"] = "done" if any(re.match(r"G\d", z) for z in single) else "open"
    state["Olroth's Boon"] = "done" if any(not re.match(r"G\d", z) for z in single) else "open"
    return {**dict.fromkeys(todo, "open"), **state}


def known(c):
    """What the log settles for the list beside the map: {name: "done", "open" or "away"}."""
    have = {k: v for k, v in points(c).items() if v != "one"}
    for rows in table()["acts"].values():
        for b in rows:
            if b["zone"] and b["zone"] not in c.zones and have.get(b["name"]) != "done":
                have[b["name"]] = "away"
    return have


def missing(c, seen):
    """seen: what the campaign map showed, {name: "open" or "done"}. Returns (sure, unsure, done):
    lists of (act, name, area, reward)."""
    have, out = points(c), ([], [], [])
    have.update({k: v for k, v in seen.items() if have.get(k) == "one"})
    rows = [(act, b) for act, rows in table()["acts"].items() for b in rows]
    rows.append((7, {"name": "Olroth's Boon", "area": "Expedition, endgame", "reward": "1 passive point", "zone": None}))
    for act, b in rows:
        state = have.get(b["name"])
        if not state:
            state = "open" if b["zone"] not in c.zones else seen.get(b["name"], "ask")
        out[{"open": 0, "one": 1, "ask": 1, "done": 2}[state]].append((act, b["name"], b["area"], b["reward"]))
    return out
