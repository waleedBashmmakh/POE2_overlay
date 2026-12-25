"""Packs the map symbols the reader needs into data/mapicons.npz. Run after update_map.mjs."""
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).parent
DATA = HERE.parent / "data"
have = {p.stem.replace("WorldMapContent", "").replace("WorldMap", ""): p for p in (HERE / "map_icons").glob("*.dds")}
table = json.loads((DATA / "bonuses.json").read_text(encoding="utf-8"))
need = {"Boss", "BossDone", "RareMonster", "RareMonsterDone", "QuestionMark", "QuestionMarkDone"}
for s in table["symbols"].values():
    need |= {*s["open"], *s["done"]}
# symbols that only one act has tell which act it is; act 6 borrows this one from act 2
need |= {n for n in have if re.match(r"Act\d_", n) and "Border" not in n and "Essence" not in n
         and n in table["marks"]}
missing = need - set(have)
if missing:
    raise SystemExit(f"not found: {sorted(missing)}")
names = sorted(need)
np.savez_compressed(DATA / "mapicons.npz", names=np.array(names),
                    icons=np.array([np.asarray(Image.open(have[n]).convert("RGBA")) for n in names], np.uint8))
print(len(names), "symbols,", (DATA / "mapicons.npz").stat().st_size, "bytes")
