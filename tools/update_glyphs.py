"""Draws the few characters the reader looks for into data/glyphs.npz, so no font has to be shipped.

    python tools/update_glyphs.py path/to/fontin-smallcaps.ttf
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SIZE = 256      # font size of the stored pictures
OUT = Path(__file__).parent.parent / "data" / "glyphs.npz"

font = ImageFont.truetype(sys.argv[1], SIZE)
top = font.getmetrics()[0]
got = {"size": SIZE, "ascent": top, "advances": np.array([font.getlength(d) for d in "0123456789"])}
wide = int(max(got["advances"])) + SIZE // 4
digits = []
for d in "0123456789":
    im = Image.new("L", (wide, top + SIZE // 4))
    ImageDraw.Draw(im).text((0, 0), d, fill=255, font=font)
    digits.append(np.asarray(im))
got["digits"] = np.array(digits)
for text in ("Stash", "Guild Stash", "Temple Console"):
    x0, y0, x1, y1 = font.getbbox(text)
    im = Image.new("L", (x1 - x0, y1 - y0))
    ImageDraw.Draw(im).text((-x0, -y0), text, fill=255, font=font)
    got[text] = np.asarray(im)
np.savez_compressed(OUT, **got)
print(OUT.name, OUT.stat().st_size, "bytes")
