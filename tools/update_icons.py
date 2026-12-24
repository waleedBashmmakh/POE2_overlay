"""Downloads the picture of every priced item once and stores small copies in data/icons.npz.

Only needed after a new league adds items:  python tools/update_icons.py
"""
import io
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import requests
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent.parent))
import prices
import reader

HOST = "https://assets.poe.ninja/"
book = prices.fetch(prices.leagues()[0])
items = {n: u for n, u in book.images.items() if u and u.startswith(HOST)}


def one(pair):
    name, url = pair
    try:
        r = requests.get(url, timeout=20)
        r.raise_for_status()
        return name, reader.icon_signature(Image.open(io.BytesIO(r.content)).convert("RGBA"))
    except Exception as e:
        print("skipped", name, e)


with ThreadPoolExecutor(6) as pool:
    got = [g for g in pool.map(one, items.items()) if g]
np.savez_compressed(reader.DATA / "icons.npz", names=np.array([g[0] for g in got]),
                    icons=np.array([g[1] for g in got], np.uint8))
print(len(got), "icons saved")
