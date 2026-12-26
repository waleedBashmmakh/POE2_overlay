"""Reads a picture of the stash: which tab is open, and the stack size in every slot.

Works only on pixels. The slot positions come from data/layouts.json and the
digits are compared with the game's own number font. No game memory, no input.
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

DATA = Path(__file__).parent / "data"
LAYOUTS = json.loads((DATA / "layouts.json").read_text(encoding="utf-8"))

UNITS = 1600            # the game's interface is laid out on a 1600-unit-high screen
ORIGIN = (24.3, 185.2)  # top-left of the tab's slot area, in those units
FOLDER_SHIFT = 52       # a tab inside a folder sits one tab row lower
PANEL_W, PANEL_H = 985, 1190


def scale_for(height):
    return height / UNITS


def panel_size(height):
    """The part of the screen worth looking at: the stash panel, top left."""
    s = scale_for(height)
    return round(PANEL_W * s), round(PANEL_H * s)


def grey(img):
    a = np.asarray(img)[..., :3].astype(np.float32)
    return a.min(axis=2)  # white text stays bright, coloured art goes dark


def slot_rect(slot, origin, s):
    return (origin[0] + slot["x"] * s, origin[1] + slot["y"] * s, slot["w"] * s, slot["h"] * s)


# ---------- which tab is open ----------
def _edges(a):
    gx = np.zeros_like(a)
    gy = np.zeros_like(a)
    gx[:, 1:] = np.abs(a[:, 1:] - a[:, :-1])
    gy[1:, :] = np.abs(a[1:, :] - a[:-1, :])
    # a border counts once, however bright it is
    return np.minimum(gx, 24), np.minimum(gy, 24)


def _frame_score(ix, iy, slots, origin, s):
    """How much brighter the slot borders are than the area just inside them."""
    h, w = ix.shape
    vals = []
    for sl in slots:
        x, y, sw, sh = slot_rect(sl, origin, s)
        x0, y0, x1, y1 = round(x), round(y), round(x + sw), round(y + sh)
        if x0 < 6 or y0 < 6 or x1 + 6 >= w or y1 + 6 >= h:
            vals.append(0.0)
            continue
        m = max(3, round(6 * s))
        sides = []
        for ex, d in ((x0, 1), (x1, -1)):
            on = ix[y0:y1, ex - m + 1:ex + m].mean(0).max()
            off = ix[y0:y1, min(ex + d * 2 * m, ex + d * 3 * m):max(ex + d * 2 * m, ex + d * 3 * m)].mean()
            sides.append(on - off)
        for ey, d in ((y0, 1), (y1, -1)):
            on = iy[ey - m + 1:ey + m, x0:x1].mean(1).max()
            off = iy[min(ey + d * 2 * m, ey + d * 3 * m):max(ey + d * 2 * m, ey + d * 3 * m), x0:x1].mean()
            sides.append(on - off)
        vals.append(float(np.median(sides)))
    return np.array(vals)


_nudge = {}         # (tab, scale) -> how far the game draws it from where its files say


def _settle(ix, iy, lay, fixed, origin, score, s):
    """A tab may be drawn a little beside where the game's files say; Fragments is, which "lower" in
    layouts.json takes care of. Finds the real place once, when the frames can be seen well."""
    key = lay["tab"], round(s, 3)
    if key not in _nudge and score < 16:
        spots = [(dx, dy) for dx in range(-6, 7, 2) for dy in range(-20, 21, 2)]
        found = np.array([np.median(_frame_score(ix, iy, fixed, (origin[0] + dx * s, origin[1] + dy * s), s)) for dx, dy in spots])
        if found.max() >= 14 and found.max() > 1.3 * score:
            # equally good all around the right place: take the middle
            _nudge[key] = tuple(np.array(spots)[found > found.max() - 1].mean(axis=0))
    dx, dy = _nudge.get(key, (0, 0))
    return origin[0] + dx * s, origin[1] + dy * s


def find_tab(g, s):
    """Returns (layout, origin) for the special tab in the picture, or None."""
    ix, iy = _edges(g)
    best = []
    for lay in LAYOUTS:
        fixed = [sl for sl in lay["slots"] if not sl.get("opt")] or lay["slots"]
        for shift in (0, FOLDER_SHIFT):
            origin = (ORIGIN[0] * s, (ORIGIN[1] + shift + lay.get("lower", 0)) * s)
            v = _frame_score(ix, iy, fixed, origin, s)
            best.append((float((v > 6).mean()), float(np.median(v)), lay, origin))
    best.sort(key=lambda b: (b[0] * min(b[1], 12)), reverse=True)
    top = best[0]
    other = next(b for b in best if b[2] is not top[2])
    if top[0] < 0.75 or top[1] < 9 or top[0] - other[0] < 0.15 and top[1] < other[1] * 1.6:
        return None
    fixed = [sl for sl in top[2]["slots"] if not sl.get("opt")] or top[2]["slots"]
    return top[2], _settle(ix, iy, top[2], fixed, top[3], top[1], s)


# ---------- the number in the corner of a slot ----------
TEXT_H = 25.0           # font size of the stack number, in interface units
TEXT_AT = (9.0, 2.0)    # where the number starts inside a slot


@lru_cache(maxsize=1)
def _glyphs():
    """Large pictures of the digits and titles, drawn by tools/update_glyphs.py."""
    with np.load(DATA / "glyphs.npz") as z:
        return {k: z[k] for k in z.files}


def _shrunk(big, left, top, k, w, h):
    """The w x h picture whose pixels are k wide in `big`, with big's corner at (left, top)."""
    edge = int(np.ceil(max(left, top, w, h) * k)) + 2
    im = Image.fromarray(np.pad(big, edge))
    x, y = edge - left * k, edge - top * k
    return np.asarray(im.resize((w, h), Image.BOX, box=(x, y, x + w * k, y + h * k)), np.float32)


@lru_cache(maxsize=4)
def _bank(px):
    """Digits at quarter-pixel offsets, each with its dark outline, as flat matrices."""
    pad = 2
    z = _glyphs()
    k = float(z["size"]) / px
    advs = [a / k for a in z["advances"]]
    w = int(np.ceil(max(advs))) + 2 * pad + 1
    h = int(np.ceil(z["ascent"] / k)) + 2 * pad + 3
    digits, fracs, weights, temps = [], [], [], []
    for d in range(10):
        for q in range(4):
            m = _shrunk(z["digits"][d], pad + q / 4, pad, k, w, h) / 255
            wt = m.copy()
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    wt = np.maximum(wt, np.roll(m, (dy, dx), (0, 1)))
            t = m - (m * wt).sum() / wt.sum()
            wt = wt / wt.sum()
            t = t / np.sqrt((wt * t * t).sum())
            digits.append(d)
            fracs.append(q / 4)
            weights.append(wt.ravel())
            temps.append((wt * t).ravel())
    return (np.array(digits), np.array(fracs), np.array(weights, np.float32),
            np.array(temps, np.float32), np.array(advs), w, h, pad)


def _best_at(g, x, y, px, xs, ys):
    """The best digit near (x, y): (score, digit, x, y)."""
    digits, fracs, weights, temps, advs, w, h, pad = _bank(px)
    spots, patches = [], []
    for dy in ys:
        for dx in xs:
            xi, yi = int(x + dx) - pad, int(y + dy) - pad
            if xi < 0 or yi < 0 or xi + w > g.shape[1] or yi + h > g.shape[0]:
                continue
            spots.append((xi + pad, yi + pad))
            patches.append(g[yi:yi + h, xi:xi + w].ravel())
    if not patches:
        return -1.0, None, 0, 0
    p = np.array(patches).T
    mean = weights @ p
    dev = np.sqrt(np.maximum(weights @ (p * p) - mean * mean, 0))
    score = np.where(dev > 22, temps @ p / np.maximum(dev, 1), -1.0)
    k, j = np.unravel_index(int(score.argmax()), score.shape)
    return float(score[k, j]), int(digits[k]), spots[j][0] + float(fracs[k]), spots[j][1]


def read_number(g, rect, s, first=0.60, more=0.59):
    """The stack size printed in a slot and how sure we are; (None, 0) if there is none."""
    px = round(TEXT_H * s, 2)
    x, y = rect[0] + TEXT_AT[0] * s, rect[1] + TEXT_AT[1] * s
    r = max(2, round(3 * s))
    c, d, gx, gy = _best_at(g, x, y, px, range(-r, r + 1), range(-r, r + 1))
    if d is None or c < first:
        return None, 0.0
    advs = _bank(px)[4]
    # the game sets digits tighter than the font does, a 1 most of all
    near = range(-round(4.5 * s), round(3 * s) + 1)
    digits, conf = [d], [c]
    while len(digits) < 5:
        c, d, gx, _ = _best_at(g, gx + advs[digits[-1]], gy, px, near, (0,))
        if d is None or c < more:
            break
        digits.append(d)
        conf.append(c)
    return int("".join(map(str, digits))), min(conf)


# ---------- free slots: recognise the item by its picture ----------
ICON = 24
_NAVY = (4, 4, 26)      # the backdrop the game puts behind a stored item


def icon_signature(img):
    """A 24x24 colour copy of an item picture on the stash backdrop."""
    base = Image.new("RGBA", img.size, _NAVY + (255,))
    base.alpha_composite(img)
    side = max(img.size)
    square = Image.new("RGB", (side, side), _NAVY)
    square.paste(base.convert("RGB"), ((side - img.width) // 2, (side - img.height) // 2))
    return np.asarray(square.resize((ICON, ICON), Image.BOX))


@lru_cache(maxsize=1)
def _icons():
    """Names, pictures ready to compare, the part of a picture that counts, and the plain pictures."""
    try:
        with np.load(DATA / "icons.npz") as z:
            names, icons = [str(x) for x in z["names"]], z["icons"].astype(np.float32)
    except OSError:
        return None
    mask = np.ones((ICON, ICON, 1), np.float32)
    mask[:10, :15] = 0      # the stack number covers this corner
    mask[17:, 17:] = 0      # and the tier mark this one
    t = icons * mask
    n = mask.sum() * 3
    t = (t - t.sum((1, 2, 3), keepdims=True) / n) * mask
    t /= np.sqrt((t * t).sum((1, 2, 3), keepdims=True)) + 1e-3
    return names, t.reshape(len(t), -1), mask, icons


def _closest(patches, icons):
    """Which of a few nearly equal pictures it is, judged by colour and only where they differ.
    The number is white on black, so it hides shapes but adds no colour of its own.
    Returns its index, or None when even that does not settle it."""
    spots = np.ptp(icons, axis=0).max(axis=2) > 40
    spots[17:, 17:] = False
    if spots.sum() < 6:
        return None

    def colour(a):
        a = a[..., spots, :]
        a = (a - a.mean(axis=-1, keepdims=True)).reshape(*a.shape[:-2], -1)
        return a / (np.sqrt((a * a).sum(axis=-1, keepdims=True)) + 1e-3)
    match = (colour(np.array(patches)) @ colour(icons).T).max(axis=0)
    first, second = np.argsort(match)[::-1][:2]
    return first if match[first] > 0.6 and match[first] - match[second] > 0.12 else None


def name_icon(rgb, rect, s):
    """The item in a free slot: (name, score, lead over the runner-up)."""
    bank = _icons()
    if bank is None:
        return None, 0.0, 0.0
    names, temps, mask, icons = bank
    n = mask.sum() * 3
    x, y, w, h = rect
    best, patches = np.full(len(names), -1.0), []
    for dx in (-2, 0, 2):
        for dy in (-2, 0, 2):
            box = [round(v) for v in (x + (dx + 1) * s, y + (dy + 1) * s, x + w + (dx - 1) * s, y + h + (dy - 1) * s)]
            p = np.asarray(Image.fromarray(rgb[max(0, box[1]):box[3], max(0, box[0]):box[2]]).resize((ICON, ICON), Image.BOX), np.float32)
            patches.append(p)
            p = p * mask
            p = (p - p.sum() / n) * mask
            best = np.maximum(best, temps @ p.ravel() / (np.sqrt((p * p).sum()) + 1e-3))
    order = best.argsort()[::-1]
    # another item with the very same picture counts as a rival: better no price than a wrong one
    top, lead = order[0], float(best[order[0]] - best[order[1]])
    if best[top] >= 0.85 and lead < 0.03:
        near = [i for i in order[:8] if best[top] - best[i] < 0.06]     # such as Bloodvials: only the lid differs
        k = _closest(patches, icons[near])
        if k is not None:
            top, lead = near[k], 0.03
    return names[top], float(best[top]), lead


def is_stored(rgb, rect):
    """True when a slot holds an item: the game puts a deep blue backdrop behind it."""
    x, y, w, h = (round(v) for v in rect)
    m, t = max(3, round(w * 0.07)), max(3, round(w * 0.12))
    strip = rgb[y + h - t:y + h - m, x + t:x + w - t].reshape(-1, 3).astype(np.int16)
    side = rgb[y + h // 3:y + h - t, x + m:x + t].reshape(-1, 3).astype(np.int16)
    p = np.concatenate([strip, side])
    return len(p) > 0 and float(np.median(p[:, 2] - p[:, 0])) >= 8


def slots_in_view(g, slots, origin, s):
    """Which slot frames can be seen, i.e. are not under a tooltip."""
    ix, iy = _edges(g)
    return _frame_score(ix, iy, slots, origin, s) > 8


def read_slot(rgb, g, slot, origin, s):
    """(item name, count) for one slot. Count None: something is there but unreadable."""
    rect = slot_rect(slot, origin, s)
    if slot["w"] != slot["h"]:
        return None                 # the crafting slot holds gear, not currency
    n, _ = read_number(g, rect, s)
    if n is None:
        return (slot["name"], None) if is_stored(rgb, rect) else None
    name = slot["name"]
    if name is None:
        name, score, lead = name_icon(rgb, rect, s)
        if score < 0.85 or lead < 0.03:
            name = None
    return name, n


# ---------- window titles: a cheap first look before any real work ----------
TITLE_PX = {"Stash": 37.0, "Guild Stash": 37.0, "Temple Console": 29.0}


@lru_cache(maxsize=16)
def _title(text, px):
    z = _glyphs()
    k = float(z["size"]) / px
    h, w = z[text].shape
    t = 255 - _shrunk(z[text], 4, 4, k, int(w / k) + 8, int(h / k) + 8)
    t -= t.mean()
    return t / np.sqrt((t * t).sum())


def title_box(where, width, s):
    """Screen area (x, y, w, h) that holds a panel title."""
    cx, cy = (492 * s, 104 * s) if where == "stash" else (width / 2, 45.5 * s)
    w, h = 150 * s, 32 * s
    return round(cx - w), round(cy - h), round(2 * w), round(2 * h)


def title_score(g, text, s):
    """How well the lettering matches; g is the title_box area."""
    best = 0.0
    r = max(2, round(5 * s))
    for px in (TITLE_PX[text] * k for k in (0.96, 0.98, 1, 1.02, 1.04)):
        t = _title(text, round(px * s, 2))
        h, w = t.shape
        cy, cx = (g.shape[0] - h) // 2, (g.shape[1] - w) // 2
        if cy < r or cx < r:
            continue
        for y in range(cy - r, cy + r + 1):
            for x in range(cx - r, cx + r + 1):
                p = g[y:y + h, x:x + w]
                d = np.sqrt(((p - p.mean()) ** 2).sum())
                if d > 1:
                    best = max(best, float((p * t).sum() / d))
    return best
