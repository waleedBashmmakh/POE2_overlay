"""Which unique the temple's Ancient Reliquary Vault holds, read from the game's own text box.

The box is read with the text reader built into Windows. It works offline and keeps nothing.
"""
import difflib
import io
import json
import re
import unicodedata
import zipfile
from pathlib import Path

DATA = Path(__file__).parent / "data"
# the box of this room, and not the name of its card in the list beside the board
BOX = re.compile(r"uniques vault|reliquary display|holds? an? |unique item", re.I)
NOISE = re.compile(r"reliquary|uniques vault|unique item|destabili|once (?:complete|accessible)|room cards|temple mods", re.I)


class Eye:
    """Windows' text reader."""

    def __init__(self):
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine
        self.engine = None
        for tag in ("en-US", "en-GB"):
            if OcrEngine.is_language_supported(Language(tag)):
                self.engine = OcrEngine.try_create_from_language(Language(tag))
                break
        self.engine = self.engine or OcrEngine.try_create_from_user_profile_languages()

    def read(self, g):
        """g: grey picture. Returns [(text, left, top, right, bottom)]."""
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter
        if not self.engine:
            return []
        h, w = g.shape
        writer = DataWriter()
        writer.write_bytes(g.astype("uint8").tobytes())
        picture = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.GRAY8, w, h)
        out = []
        for line in self.engine.recognize_async(picture).get().lines:
            r = [word.bounding_rect for word in line.words]
            out.append((line.text, min(b.x for b in r), min(b.y for b in r),
                        max(b.x + b.width for b in r), max(b.y + b.height for b in r)))
        return out


def plain(text):
    text = unicodedata.normalize("NFKD", text.replace("ø", "o").replace("Ø", "O"))
    return " ".join(re.sub(r"[^a-z ]", "", "".join(c for c in text if not unicodedata.combining(c)).lower().replace("-", " ")).split())


def names():
    with zipfile.ZipFile(DATA / "uniques.zip") as z:
        return json.loads(z.read("names.json"))


def picture(name):
    """The item's picture as webp bytes, or None."""
    with zipfile.ZipFile(DATA / "uniques.zip") as z:
        n = json.loads(z.read("names.json")).get(name)
        return z.read(n) if n else None


def find(lines, known, height):
    """The unique named in the room's text box: its name, "" if the box is open but no known
    name can be read in it, None if the box is not open."""
    box = next((l for l in lines if BOX.search(l[0]) and not re.search("sacrifice", l[0], re.I)), None)
    if not box:
        return None
    near = [l for l in lines if l[3] > box[1] - .1 * height and l[1] < box[3] + .1 * height
            and box[2] - .25 * height < l[2] < box[4] + .45 * height]
    near.sort(key=lambda l: l[2])
    look = {plain(n): n for n in known}
    texts = [plain(l[0]) for l in near]
    texts += [f"{a} {b}" for a, b in zip(texts, texts[1:])]         # a long name on two lines
    whole = [key for key in look if any(re.search(rf"\b{re.escape(key)}\b", t) for t in texts)]
    if whole:
        return look[max(whole, key=len)]
    tight = {t.replace(" ", "") for t in texts}                     # a stray space inside a word
    for key in look:
        if key.replace(" ", "") in tight:
            return look[key]
    best, name = 0.84, ""
    for line, text in zip([l[0] for l in near] + [""] * len(near), texts):
        words = text.split()
        if NOISE.search(line):
            continue
        for key, real in look.items():
            n = len(key.split())
            if len(key) < 6:
                continue
            for i in range(max(1, len(words) - n + 1)):
                close = difflib.SequenceMatcher(None, key, " ".join(words[i:i + n]))
                if close.real_quick_ratio() > best and close.ratio() > best:
                    best, name = close.ratio(), real
    return name


def text_of(lines):
    return " / ".join(l[0] for l in lines if BOX.search(l[0]))[:300]
