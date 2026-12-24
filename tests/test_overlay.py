"""Run from the project folder:  python -m unittest discover tests

The pictures are real stash panels at 1080p; every number was checked by eye. They are not part
of the repository, so the tests that need them are skipped where they are missing.
"""
import hashlib
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import prices
import reader
import update
from watcher import StashReader

needs_pictures = unittest.skipUnless((HERE / "currency_a.png").exists(), "no pictures here")

ORDER = ["Orb of Transmutation", "Greater Orb of Transmutation", "Perfect Orb of Transmutation", "Orb of Alchemy",
         "Vaal Orb", "Orb of Annulment", "Lesser Jeweller's Orb", "Greater Jeweller's Orb", "Perfect Jeweller's Orb",
         "Orb of Augmentation", "Greater Orb of Augmentation", "Perfect Orb of Augmentation", "Orb of Chance",
         "Fracturing Orb", "Divine Orb", "Artificer's Orb", "Regal Orb", "Greater Regal Orb", "Exalted Orb",
         "Greater Exalted Orb", "Chaos Orb", "Greater Chaos Orb", "Arcanist's Etcher", "Armourer's Scrap",
         "Blacksmith's Whetstone", "Glassblower's Bauble", "Gemcutter's Prism", "Scroll of Wisdom",
         "Regal Shard", "Chance Shard"]
TRUTH = {
    "currency_a": [99, 158, 25, 90, 31, 1, 48, 11, 2, 83, 154, 8, 9, 2, 12, 31, 53, 3, 12, 0, 34, 3, 10, 29, 31, 1, 8, 406, 7, 1],
    "currency_b": [97, 153, 24, 87, 33, 0, 46, 11, 2, 82, 150, 8, 9, 1, 12, 29, 50, 3, 24, 0, 28, 3, 10, 28, 31, 1, 4, 406, 2, 0],
    "currency_c": [65, 15, 1, 19, 9, 0, 10, 0, 1, 97, 16, 0, 0, 0, 14, 9, 19, 0, 26, 1, 3, 0, 3, 12, 11, 1, 8, 0, 9, 5],
}
FREE = {"currency_a": [5, 1, 3, 2, 2], "currency_b": [5, 1, 3, 2, 2], "currency_c": [2, 1, 3, 6, 2, 1, 1]}


def look(name, height, cursor=None):
    im = Image.open(HERE / f"{name}.png").convert("RGB")
    k = height / 1080
    if k != 1:
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    return StashReader().look(np.asarray(im), reader.scale_for(height), cursor)


class Stash(unittest.TestCase):
    @needs_pictures
    def test_every_currency_stack(self):
        for name, truth in TRUTH.items():
            for height in (1080, 1440, 2160):
                with self.subTest(name=name, height=height):
                    st = look(name, height)
                    self.assertEqual(st["tab"], "Currency")
                    fixed = {sl["name"]: st["items"][i][1] for i, sl in enumerate(st["slots"]) if sl["name"] and i in st["items"]}
                    self.assertEqual(fixed, {n: c for n, c in zip(ORDER, truth) if c})
                    free = [st["items"][i][1] for i, sl in enumerate(st["slots"]) if not sl["name"] and i in st["items"]]
                    self.assertEqual(free, FREE[name])

    @needs_pictures
    def test_free_slots_are_named_or_left_out(self):
        st = look("currency_a", 1440)
        names = [st["items"][i][0] for i, sl in enumerate(st["slots"]) if not sl["name"] and i in st["items"]]
        self.assertEqual(names, ["Gnawed Rib", "Gnawed Collarbone", "Gnawed Jawbone", "Omen of Sinistral Necromancy", "Preserved Cranium"])

    @needs_pictures
    def test_tooltip_hides_slots_and_is_reported(self):
        st = look("essences_tooltip", 1440, (805, 440))
        self.assertEqual(st["tab"], "Essences")
        self.assertGreater(st["unseen"], 5)
        by = {sl["name"]: st["items"].get(i) for i, sl in enumerate(st["slots"])}
        self.assertIsNone(by["Perfect Essence of the Mind"])            # under the tooltip
        self.assertEqual(by["Perfect Essence of Sorcery"][1], 1)        # under the mouse
        self.assertEqual(by["Greater Essence of Electricity"][1], 6)

    @needs_pictures
    def test_remembers_covered_slots(self):
        r, s = StashReader(), reader.scale_for(1080)
        a = np.asarray(Image.open(HERE / "currency_a.png").convert("RGB"))
        before = r.look(a, s)["items"]
        covered = a.copy()
        covered[130:300, 150:660] = 5
        self.assertEqual(r.look(covered, s)["items"], before)

    @needs_pictures
    def test_a_change_counts_when_seen_twice(self):
        r, s = StashReader(), reader.scale_for(1080)
        a, b = (np.asarray(Image.open(HERE / f"{n}.png").convert("RGB")) for n in ("currency_a", "currency_b"))
        before = r.look(a, s)["items"]
        self.assertEqual(r.look(b, s)["items"], before)         # one odd look changes nothing
        self.assertEqual(r.look(a, s)["items"], before)
        self.assertEqual(r.look(b, s)["items"], before)
        self.assertEqual(r.look(b, s)["items"], look("currency_b", 1080)["items"])

    @needs_pictures
    def test_the_mouse_changes_nothing(self):
        r, s = StashReader(), reader.scale_for(1080)
        a = np.asarray(Image.open(HERE / "currency_a.png").convert("RGB"))
        first = r.look(a, s)
        for x in range(40, 640, 25):
            st = r.look(a, s, (x, 90))
            self.assertEqual((st["items"], st["clear"]), (first["items"], first["clear"]))

    def test_other_screens_are_not_a_stash(self):
        rng = np.random.default_rng(1)
        for a in (np.zeros((803, 665, 3), np.uint8), rng.integers(0, 255, (803, 665, 3), np.uint8)):
            self.assertIsNone(StashReader().look(a, reader.scale_for(1080)))

    @needs_pictures
    def test_title(self):
        s = reader.scale_for(1080)
        x, y, w, h = reader.title_box("stash", 1920, s)
        g = np.asarray(Image.open(HERE / "currency_a.png").convert("L").crop((x, y, x + w, y + h)), np.float32)
        self.assertGreater(reader.title_score(g, "Stash", s), 0.6)
        self.assertLess(reader.title_score(g, "Temple Console", s), 0.2)


class Prices(unittest.TestCase):
    PAGE = {"core": {"primary": "divine", "rates": {"exalted": 300.0, "chaos": 25.0}, "items": [{"id": "chaos", "name": "Chaos Orb"}]},
            "items": [{"id": "x", "name": "Thing"}], "lines": [{"id": "x", "primaryValue": 0.5}, {"id": "chaos", "primaryValue": 0.04}]}

    def test_units(self):
        b = prices.parse("L", [self.PAGE])
        self.assertEqual([b.price("Thing", u) for u in prices.UNITS], [0.5, 150.0, 12.5])
        self.assertAlmostEqual(b.price("Chaos Orb", "chaos"), 1.0)
        self.assertIsNone(b.price("Unheard of", "divine"))

    def test_other_primary(self):
        page = {"core": {"primary": "exalted", "rates": {"divine": 1 / 300, "chaos": 1 / 12}, "items": []},
                "items": [{"id": "x", "name": "Thing"}], "lines": [{"id": "x", "primaryValue": 150}]}
        b = prices.parse("L", [page])
        self.assertAlmostEqual(b.price("Thing", "divine"), 0.5)
        self.assertAlmostEqual(b.price("Thing", "exalted"), 150)
        self.assertAlmostEqual(b.price("Thing", "chaos"), 12.5)

    def test_show(self):
        self.assertEqual([prices.show(v) for v in (None, 0, 0.00001, 0.0012, 0.05, 1.5, 12, 310.9, 1234, 45678)],
                         ["–", "0", "<.0001", "0.0012", "0.050", "1.50", "12.0", "311", "1.2k", "46k"])


class Updates(unittest.TestCase):
    URL = "https://github.com/a/b/releases/download/v1.2.0/app.zip"

    def release(self, tag="v1.2.0", url=URL, digest="sha256:" + "0" * 64):
        return {"tag_name": tag, "assets": [{"browser_download_url": url, "digest": digest}]}

    def test_only_a_newer_one_from_the_same_place(self):
        self.assertEqual(update.newer(self.release(), "a/b", "1.1.9")["version"], "1.2.0")
        self.assertIsNone(update.newer(self.release(), "a/b", "1.2.0"))
        self.assertIsNone(update.newer(self.release(), "a/b", "1.10.0"))
        self.assertIsNone(update.newer(self.release(), "other/b", "1.0.0"))
        self.assertIsNone(update.newer(self.release(url="https://example.com/app.zip"), "a/b", "1.0.0"))
        self.assertIsNone(update.newer(self.release(digest=None), "a/b", "1.0.0"))

    def test_source_copy_never_asks(self):
        self.assertIsNone(update.repository())
        self.assertIsNone(update.check())

    def test_unpack(self):
        def zipped(names):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                for n in names:
                    z.writestr(n, "x")
            return b.getvalue(), hashlib.sha256(b.getvalue()).hexdigest()

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "runtime").mkdir()
            (root / "runtime" / "requirements.txt").write_text("x")
            data, sha = zipped(["requirements.txt", "overlay.py"])
            with self.assertRaises(RuntimeError):
                update.unpack(data, "0" * 64, root)
            for bad in ("../evil.py", "C:/evil.py", "/evil.py"):
                with self.assertRaises(RuntimeError):
                    update.unpack(*zipped(["requirements.txt", bad]), root)
            self.assertFalse((root / "app.new").exists())
            self.assertTrue(update.unpack(data, sha, root))
            self.assertTrue((root / "app.new" / "overlay.py").is_file())
            (root / "runtime" / "requirements.txt").write_text("other libraries")
            self.assertFalse(update.unpack(data, sha, root))


if __name__ == "__main__":
    unittest.main()
