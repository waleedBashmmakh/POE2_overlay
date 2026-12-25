"""Finds the symbols on the campaign map and says which permanent bonuses are still missing.

The game draws a symbol in full colour while its bonus can still be taken, and grey and crossed
out once it is yours. The symbols always have the same size, so they are searched for as they are.
"""
import json
from functools import lru_cache

import numpy as np
from PIL import Image

from reader import DATA

WORK = 720              # the picture is searched at this height
SCALE = 0.28            # size of a symbol there, compared with its picture in the game files
SURE = 0.88             # how well a symbol has to match
PLAIN = ("Boss", "BossDone", "RareMonster", "RareMonsterDone", "QuestionMark", "QuestionMarkDone")     # the same symbols without the plus
FAST = sorted(2 ** a * 3 ** b * 5 ** c for a in range(3, 12) for b in range(4) for c in range(4))     # quick to transform
WEIGHT = np.array([0.3, 0.6, 0.1], np.float32)


@lru_cache(maxsize=1)
def table():
    t = json.loads((DATA / "bonuses.json").read_text(encoding="utf-8"))
    t["acts"] = {int(a): rows for a, rows in t["acts"].items()}
    return t


@lru_cache(maxsize=1)
def _icons():
    with np.load(DATA / "mapicons.npz") as z:
        return dict(zip(z["names"].tolist(), z["icons"]))


def _soft(a):
    """A touch of blur, so half a pixel more or less does not matter."""
    a = np.pad(a, 1, "edge")
    a = a[:-2] + 2 * a[1:-1] + a[2:]
    return (a[:, :-2] + 2 * a[:, 1:-1] + a[:, 2:]) / 16


@lru_cache(maxsize=512)
def _symbol(name, k):
    """(grey picture, mask, corner relative to the middle of the symbol)"""
    n = round(136 * k)
    a = np.asarray(Image.fromarray(_icons()[name]).resize((n, n), Image.LANCZOS), np.float32)
    solid = a[..., 3] > 128
    ys, xs = np.where(solid)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    a = a[y0:y1, x0:x1]
    return _soft(a[..., :3] @ WEIGHT), (a[..., 3] > 216).astype(np.float32), x0 - n / 2, y0 - n / 2


class _Picture:
    def __init__(self, rgb):
        h, w, _ = rgb.shape
        self.zoom = h / WORK
        small = Image.fromarray(rgb).resize((round(w / self.zoom), WORK), Image.LANCZOS)
        self.g = g = _soft(np.asarray(small, np.float32) @ WEIGHT)
        self.shape = [next(m for m in FAST if m >= n + 45) for n in g.shape]
        self.f, self.f2 = np.fft.rfft2(g, self.shape), np.fft.rfft2(g * g, self.shape)

    def match(self, name, k, least=SURE):
        """[(score, middle x, middle y, strength)] of one symbol; strength 1 = as bright as in the files."""
        t, w, cx, cy = _symbol(name, k)
        h, wd = t.shape
        n = w.sum()
        t = (t - (t * w).sum() / n) * w
        power = (t * t).sum()

        def slide(spectrum, kernel):
            out = np.fft.irfft2(spectrum * np.conj(np.fft.rfft2(kernel, self.shape)), self.shape)
            return out[:self.g.shape[0] - h + 1, :self.g.shape[1] - wd + 1]
        c, mean = slide(self.f, t), slide(self.f, w) / n
        var = np.maximum(slide(self.f2, w) - n * mean * mean, n * 36)
        r = c / np.sqrt(power * var)
        found = []
        while len(found) < 60:
            y, x = np.unravel_index(r.argmax(), r.shape)
            s = float(r[y, x])
            if s < least:
                break
            found.append((s, x - cx, y - cy, float(c[y, x] / power)))
            r[max(0, y - 9):y + 10, max(0, x - 9):x + 10] = -1
        return found


def _best(hits):
    """hits: (score, x, y, strength, name). Of symbols on the same spot only the best stays."""
    kept = []
    for h in sorted(hits, reverse=True):
        if all((h[1] - o[1]) ** 2 + (h[2] - o[2]) ** 2 > 100 for o in kept):
            kept.append(h)
    return kept


def find(rgb, stop=lambda: False, early=lambda got: None):
    """rgb: the whole game picture. None if it is not the campaign map, else
    {"act": number or None, "marks": [{"kind", "open", "x", "y", "r"}]} in pixels of the picture.
    early gets the same before the act is known, which takes longest."""
    p = _Picture(rgb)
    # is this the map at all? it always shows some plain skulls or question marks
    k, hits = 0, []
    for size in (SCALE, SCALE * 0.96, SCALE * 1.04):
        got = [h for n in ("Boss", "RareMonster", "BossDone") for h in p.match(n, size)]
        if sum(h[0] for h in _best([(*h, "") for h in got])) > sum(h[0] for h in _best([(*h, "") for h in hits])):
            k, hits = size, got
        if stop():
            return None
        if len(_best([(*h, "") for h in hits])) >= 3:
            break
    if len(_best([(*h, "") for h in hits])) < 3:
        return None
    t = table()
    state = {n: (kind, key == "open") for kind, s in t["symbols"].items() for key in ("open", "done") for n in s[key]}
    hits = []
    for n in (*PLAIN, *state):
        # the plus is small, so a symbol with one hardly beats the same symbol without
        extra = 0 if n not in state else 0.035 if state[n][1] else 0.02
        hits += [(h[0] + extra, *h[1:], n) for h in p.match(n, k)]
        if stop():
            return None
    best = _best(hits)
    marks = []
    for score, x, y, strength, n in best:
        if n in state:
            kind, still = state[n]
            marks.append({"kind": kind, "open": still and strength > 0.75, "x": float(x * p.zoom), "y": float(y * p.zoom),
                          "r": 17 * p.zoom})
    marks.sort(key=lambda m: (m["y"], m["x"]))
    early({"act": None, "marks": marks})
    act, sure = None, 0
    for n, a in t["marks"].items():
        if n in state:
            top = max((h[0] for h in best if h[4] == n), default=0)
        elif sure:
            continue
        else:
            top = max((h[0] for h in p.match(n, k)), default=0)
        if top > sure:
            act, sure = a, top
        if stop():
            return None
    return {"act": act, "marks": marks}


def summary(got, known={}):
    """What to write beside the map: (title, [(state, name, area, reward)], note).

    state: "open" still to take, "done", "one" one of several that look alike,
    "away" not on the map yet, "ask" the map does not show it.
    known: what the game's log settles, {name: "done", "open" or "away"}."""
    act, marks = got["act"], got["marks"]
    left = sum(m["open"] for m in marks)
    if not act:
        return (f"{left} bonuses to take" if left != 1 else "1 bonus to take", [], "Point at a circled symbol to see what it is")
    rows, note = [], ""
    bonuses = table()["acts"][act]
    for kind in dict.fromkeys(b["symbol"] for b in bonuses):
        group = [b for b in bonuses if b["symbol"] == kind]
        if kind is None:
            states = [known.get(b["name"], "ask") for b in group]
        elif len(group) > 1 and any(b["name"] in known for b in group):
            marked = [m["open"] for m in marks if m["kind"] == kind]
            sure = [known.get(b["name"]) for b in group]
            still = sum(marked) - sure.count("open")
            done = len(marked) - sum(marked) - sure.count("done")
            rest = sure.count(None)
            guess = "open" if still >= rest else "done" if done >= rest else "one"
            states = [s or guess for s in sure]
            if "one" in states:
                note = f"Bosses marked ? look alike: {max(still, 0)} of them to take"
        else:
            still = sum(m["open"] for m in marks if m["kind"] == kind)
            done = sum(not m["open"] for m in marks if m["kind"] == kind)
            alone = len({"open": still, "done": done, "away": len(group) - still - done}.items() - {("open", 0), ("done", 0), ("away", 0)}) == 1
            one = "open" if still else "done" if done else "away"
            states = [one if alone or len(group) == 1 else "one"] * len(group)
            if "one" in states:
                parts = [f"{still} to take"] * bool(still) + [f"{done} done"] * bool(done)
                away = len(group) - still - done
                note = "Bosses that look alike: " + ", ".join(parts + [f"{away} not on the map yet"] * (away > 0))
        rows += [(s, b["name"], b["area"], b["reward"]) for s, b in zip(states, group)]
    order = ("open", "one", "away", "ask", "done")
    return f"Act {act}: {left} to take on this map", sorted(rows, key=lambda r: order.index(r[0])), note
