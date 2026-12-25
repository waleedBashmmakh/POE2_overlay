"""How many Energised Crystals are left, read from the counter under the console's Run Temple button."""
import reader

PER_RUN = 6
# where the counter is and how large its digits are, in parts of the picture's height
LEFT, RIGHT, TOP, SIZE = -0.035, 0.075, 0.950, 0.01635      # left and right of the middle
SURE = 0.82


def read(g):
    """g: grey picture of the whole game. Returns (crystals, limit), or None if no counter shows."""
    h, w = g.shape
    px = round(SIZE * h, 2)
    advances = reader._bank(px)[4]
    top, around = round(TOP * h), range(-round(h / 480), round(h / 480) + 1)
    found = []
    for x in range(round(w / 2 + LEFT * h), round(w / 2 + RIGHT * h)):
        score, digit, at, _ = reader._best_at(g, x, top, px, (0,), around)
        if digit is not None and score >= SURE:
            found.append((score, digit, at))
    row = []
    for score, digit, at in sorted(found, reverse=True):        # the clearest digit wins its place
        if all(abs(at - other[2]) > 0.3 * px for other in row):
            row.append((score, digit, at))
    row.sort(key=lambda d: d[2])
    # digits of one number stand close together; the stroke between the two numbers leaves a gap
    parts = [""]
    for i, (_, digit, at) in enumerate(row):
        if i:
            gap = at - row[i - 1][2] - advances[row[i - 1][1]]
            if gap > 0.9 * px:
                return None
            if gap > 0.12 * px:
                parts.append("")
        parts[-1] += str(digit)
    if len(parts) != 2 or not all(1 <= len(p) <= 2 for p in parts):
        return None
    count, limit = map(int, parts)
    return (count, limit) if limit and limit % PER_RUN == 0 and count <= limit <= 60 else None


class Counter:
    """Follows the counter while the console is open. The game hides it once the temple is
    powered, so when it goes away the crystals of one run have been used."""

    def __init__(self):
        self.now = self.maybe = None
        self.gone = 0

    def look(self, got):
        """got: what read() returned. Returns (crystals, limit) when that is news, else None."""
        if got is None:
            self.maybe = None
            self.gone += 1
            if self.gone == 3 and self.now and self.now[0] >= PER_RUN:
                self.now, used = None, self.now
                return used[0] - PER_RUN, used[1]
            return None
        self.gone = 0
        news = got == self.maybe and got != self.now      # the same twice in a row
        self.maybe = got
        if news:
            self.now = got
            return got
        return None
