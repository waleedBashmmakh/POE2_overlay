"""Downloads the picture of every unique once and stores small copies in data/uniques.zip.

Only needed after a new league adds uniques:  python tools/update_uniques.py
"""
import io
import json
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent.parent))
import prices
import uniques

HOST = "https://web.poecdn.com/"
found = {}
for page in prices.unique_pages(prices.leagues()[0]):
    for line in page["lines"]:
        if line["name"] not in found or not prices.SPECIAL.match(line["baseType"]):
            found[line["name"]] = line.get("icon") or ""


def one(pair):
    name, url = pair
    try:
        if not url.startswith(HOST):
            raise ValueError("no picture")
        r = requests.get(url, timeout=20)
        r.raise_for_status()
        im = Image.open(io.BytesIO(r.content)).convert("RGBA")
        im.thumbnail((112, 112), Image.LANCZOS)
        out = io.BytesIO()
        im.save(out, "WEBP", quality=82)
        return name, out.getvalue()
    except Exception as e:
        print("skipped", name, e)
        return name, None


with ThreadPoolExecutor(6) as pool:
    got = list(pool.map(one, sorted(found.items())))
index = {}
with zipfile.ZipFile(uniques.DATA / "uniques.zip", "w", zipfile.ZIP_STORED) as z:
    for i, (name, data) in enumerate(got):
        index[name] = f"{i}.webp" if data else None
        if data:
            z.writestr(zipfile.ZipInfo(f"{i}.webp"), data)
    z.writestr(zipfile.ZipInfo("names.json"), json.dumps(index, ensure_ascii=False))
print(sum(v is not None for v in index.values()), "of", len(index), "pictures saved")
