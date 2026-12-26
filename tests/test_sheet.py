"""The cheat sheet, the item check and the app around them. Run:  python -m unittest discover tests

No window is shown and nothing outside is asked: Qt draws into memory, with a clipboard of its own.
"""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import history
import itemcheck
import mapreader
import prices
import reader
import sheet

FACTS = sheet.Sheet()
JUDGE = itemcheck.Judge(FACTS)
RING = """Item Class: Rings
Rarity: Rare
Doom Loop
Sapphire Ring
--------
Requires: Level 65
--------
Item Level: 81
--------
+27% to Cold Resistance (implicit)
--------
+145 to maximum Life
+38% to Fire Resistance
+22% to Chaos Resistance
Adds 1 to 65 Lightning damage to Attacks
"""
EXACT = """Item Class: Rings
Rarity: Rare
Doom Loop
Sapphire Ring
--------
Requirements:
Level: 65
--------
Item Level: 81
--------
{ Implicit Modifier — Elemental, Cold, Resistance }
+27(20-30)% to Cold Resistance
--------
{ Prefix Modifier "Virile" (Tier: 1) — Life }
+127(120-139) to maximum Life
{ Suffix Modifier "of Magma" (Tier: 2) — Elemental, Fire, Resistance }
+38(36-40)% to Fire Resistance
"""
WAYSTONE = """Item Class: Waystones
Rarity: Rare
Blighted Passage
Waystone (Tier 15)
--------
Waystone Tier: 15
Revives Available: 0 (augmented)
Monster Pack Size: +26% (augmented)
Waystone Drop Chance: +105% (augmented)
--------
Item Level: 80
--------
Monsters deal 22% of Damage as Extra Chaos
-9% maximum Player Resistances
Players gain 33% reduced Flask Charges
25% more Waystones found in Area
--------
Can be used in a Map Device, allowing you to enter a Map. Waystones can only be used once.
"""
TABLET = """Item Class: Tablet
Rarity: Magic
Teeming Breach Tablet of the Horde
--------
Item Level: 79
--------
39% increased number of Magic Monsters
Breaches have 6% increased Monster density
--------
Can be used in a personal Map Device to add modifiers to a Map.
"""
UNIQUE = """Item Class: Belts
Rarity: Unique
Mageblood
Utility Belt
--------
Requires: Level 55
--------
Item Level: 82
--------
Has 2 Charm Slots (implicit)
--------
+38 to Dexterity
Legacy of Ruby
--------
Rivers of power coursed through their veins.
--------
Corrupted
"""
BOW = """Item Class: Bows
Rarity: Magic
Heavy Warden Bow of Mastery
--------
Physical Damage: 50-90 (augmented)
Fire Damage: 10-20 (augmented)
Attacks per Second: 1.20
--------
Item Level: 40
--------
45% increased Physical Damage
"""
ORB = """Item Class: Stackable Currency
Rarity: Currency
Chaos Orb
--------
Stack Size: 12/20
--------
Removes a random modifier and augments a Rare item with a new random modifier
--------
Right click this item then left click a rare item to apply it.
"""


def book():
    b = prices.Book("Test", 0.0, {"Divine Orb": 1.0, "Chaos Orb": .01, "Morior Invictus": 4.0, "Ab Aeterno": .1, "Omen of Light": 13.0, "Omen of Whittling": 3.7},
                    {"divine": 1.0, "exalted": 60.0, "chaos": 100.0})
    b.trend = {"Divine Orb": 0.2, "Chaos Orb": -12.4}
    return b


class Facts(unittest.TestCase):
    def test_every_part_is_there(self):
        f = FACTS.facts
        self.assertRegex(f["patch"], r"^\d+\.\d+\.\d+")
        for part, least in (("words", 800), ("items", 550), ("waystone", 20), ("tablets", 80), ("chaos", 35), ("sekhemas", 80), ("content", 100), ("atlas", 350),
                            ("instil", 900), ("keystones", 30), ("shapes", 300), ("troops", 60), ("areas", 400), ("gems", 900)):
            self.assertGreater(len(f[part]), least, part)
        for text in json.dumps([f["words"], f["items"], f["atlas"], f["instil"], f["waystone"]], ensure_ascii=False).split('"'):
            self.assertNotRegex(text, r"DNT|\{\d|<<|\[\w+\|", text[:80])     # nothing unfinished, no markup

    def test_known_numbers(self):
        f = FACTS.facts
        self.assertEqual([s[1] for s in f["penalty"]], [0, -10, -20, -30, -40, -50, -60])
        self.assertEqual(dict(f["tiers"])["Perfect Chaos Orb"], 50)
        self.assertIn("lowest level modifier", f["items"]["Omen of Whittling"][1])
        best = next(lad[0] for lad in itemcheck.ladders(f, f["affixes"]["bases"]["Sapphire Ring"][0]) if lad[0][4][0][0] == "+#% to Fire Resistance")
        self.assertEqual((best[2], best[4][0][1]), (82, [[41, 45]]))

    def test_every_waystone_modifier_can_be_searched(self):
        for mod, _, _, _, _, texts in FACTS.facts["waystone"]:
            marks = {m: "fine" for m, *_ in FACTS.facts["waystone"]} | {mod: "deadly"}
            asked = sheet.stash_search(sheet.Sheet(marks))[2:-1]
            hits = [m for m, *_, t in FACTS.facts["waystone"] if any(asked in x.lower() for x in t)]
            self.assertEqual(hits, [mod], asked)


class Guide(unittest.TestCase):
    def test_links_and_items_exist(self):
        known = set(FACTS.facts["items"]) | set(FACTS.facts["gems"])
        for p in FACTS.pages.values():
            self.assertTrue(p.rows or p.id in ("start", "worth", "search"), p.id)
            for r in p.rows:
                if r.go:
                    self.assertIn(r.go, FACTS.pages if not r.go.startswith("pool:") else [r.go], r.title)
                for name in sheet.ITEM.findall(r.title + r.text):
                    self.assertEqual(name, name.strip())
        for name in ("Origin Core", "Breachlord Sac", "Call of the Shadows", "Sevira's First Signet", "Omen of Abyssal Echoes", "Preserved Vertebrae"):
            self.assertIn(name, known)

    def test_supplies_name_real_areas(self):
        areas = {a[0].lower().removeprefix("the ") for a in FACTS.facts["areas"].values()}
        self.assertEqual([r.title for r in FACTS.pages["supplies"].rows if not r.head and r.title.lower().removeprefix("the ") not in areas], [])

    def test_the_right_page_opens(self):
        for code, page in (("Sanctum_2_Foyer_1", "sekhemas"), ("MapUberBoss_Ritual", "ritual"), ("BreachDomain_01", "bosses"), ("Conquerors_Castle_Vampire", "league"),
                           ("IncursionHubEndgame", "temple"), ("Abyss_Depths1", "abyss"), ("ExpeditionLogBook_Reef", "expedition"), ("MapRazedFields", "start"),
                           ("HideoutDivine", "start"), ("G1_11", "start"), ("Unheard_Of", "start"), (None, "start")):
            self.assertEqual(FACTS.page_for(code), page, code)
        self.assertEqual(FACTS.page_for("HideoutDivine", "Ritual"), "ritual")
        self.assertEqual(FACTS.page_for("HideoutDivine", "temple"), "temple")
        for tab in reader.LAYOUTS:
            self.assertIn(FACTS.page_for(None, tab["tab"]), FACTS.pages)

    def test_the_area_page(self):
        me = mock.Mock(level=12)
        rows = sheet.start_rows(FACTS, "G1_11", 10, me, [("open", "The Crowbell", "2 passive points")])
        told = " ".join(f"{r.title} {r.text} {r.tag}" for r in rows)
        for part in ("Hunting Grounds", "Area level 10", "you are level 12", "2 passive points take it", "Exalted Orb"):
            self.assertIn(part, told)
        told = " ".join(f"{r.title} {r.text}" for r in sheet.start_rows(FACTS, "MapRazedFields", 79))
        self.assertIn("Tier 15", told)
        self.assertIn("Elvara", told)
        self.assertIn("-60%", told)
        self.assertNotIn("level", " ".join(r.text for r in sheet.start_rows(FACTS, "HideoutDivine", 65))[:40])

    def test_marks_are_kept(self):
        kept = {}
        s = sheet.Sheet(kept)
        self.assertEqual(s.mark("MapMonsterCritIncrease"), "deadly")
        self.assertEqual(s.next_mark("MapMonsterCritIncrease"), "good")
        self.assertEqual(kept, {"MapMonsterCritIncrease": "good"})
        self.assertNotIn("critical", sheet.stash_search(s))


class Search(unittest.TestCase):
    def test_finds_the_thing_itself_first(self):
        for words, first in (("divine orb", "Divine Orb"), ("whittling", "Omen of Whittling"), ("culling strike", "Culling Strike"), ("breachlord sac", "Breachlord Sac")):
            self.assertEqual(FACTS.search(words)[0].title, first)

    def test_all_words_in_any_order(self):
        found = FACTS.search("fire resistance maximum")
        self.assertTrue(found)
        for r in found:
            for w in ("fire", "resistance", "maximum"):
                self.assertIn(w, r.low[1])
        self.assertEqual(FACTS.search("qqzzxx"), [])
        self.assertEqual(FACTS.search("  "), [])

    def test_a_boss_brings_its_key_and_drops(self):
        under = {(r.under.split(" ·")[0], r.title) for r in FACTS.search("aberration")}
        self.assertTrue({("The Aberration", "Key"), ("The Aberration", "Drops")} <= under)

    def test_uniques_join_in(self):
        extra = [sheet.Row("Mageblood", "Utility Belt. Legacy of Ruby", item="Mageblood")]
        self.assertEqual(FACTS.search("mageblood", extra)[0].item, "Mageblood")


class CopiedItem(unittest.TestCase):
    def test_other_texts_are_left_alone(self):
        for text in ("", "hello", "my password", "Rarity: Rare\nItem Class: Rings"):
            self.assertIsNone(JUDGE.item(text))
        for text in ("Item Class: ", "Item Class: Rings\nRarity: Rare\n", "Item Class: X\nRarity: Y\nZ\n--------\n--------\n", RING.replace("--------\n+145", "--------\n--------\n{ broken\n+145")):
            it = JUDGE.item(text)               # odd ones must not stop the overlay
            if it:
                JUDGE.card(it, lambda n, times=1: None)
                JUDGE.trade_link(it, "X")

    def test_tiers_from_numbers(self):
        it = JUDGE.item(RING.replace("+145", "+87"))
        got = {l.text: (l.side, l.tier, l.of) for l in it.lines if not l.kind}
        self.assertEqual(got["+87 to maximum Life"][:2], ("prefix", 3))
        self.assertEqual(got["+38% to Fire Resistance"], ("suffix", 2, 8))
        self.assertEqual(JUDGE.open_sides(it), (1, 1))
        self.assertIn("item level 82", next(l.note for l in it.lines if "Fire" in l.text))
        self.assertEqual(it.lines[0].kind, "implicit")

    def test_a_sum_of_two_is_not_called_a_tier(self):
        it = JUDGE.item(RING)
        life = next(l for l in it.lines if "Life" in l.text)
        self.assertEqual((life.tier, life.tag), (0, ""))
        self.assertIsNone(JUDGE.open_sides(it))

    def test_the_games_own_tiers(self):
        it = JUDGE.item(EXACT)
        life = next(l for l in it.lines if "Life" in l.text)
        self.assertEqual((life.text, life.side, life.tier, life.sure), ("+127 to maximum Life", "prefix", 1, True))
        self.assertAlmostEqual(life.roll, 7 / 19, 2)
        self.assertEqual(JUDGE.open_sides(it), (2, 2))

    def test_waystone(self):
        it = JUDGE.item(WAYSTONE)
        self.assertEqual([l.tag for l in it.lines if not l.kind], ["deadly", "careful", "fine"])
        (name, below, big, tag), lines = JUDGE.card(it, lambda n, times=1: None)
        self.assertEqual((big, tag), ("1 deadly modifier", "deadly"))
        self.assertIn("Waystone Drop Chance +105%", below)
        self.assertEqual(len(lines), 3)         # rewards and the description are not dangers
        easy = JUDGE.card(JUDGE.item(WAYSTONE.replace("-9% maximum Player Resistances\n", "").replace("Monsters deal 22% of Damage as Extra Chaos\n", "")), lambda n, times=1: None)
        self.assertEqual(easy[0][3], "good")

    def test_tablet(self):
        it = JUDGE.item(TABLET)
        self.assertEqual(it.base, "Breach Tablet")
        self.assertEqual([(l.note, l.tag) for l in it.lines], [("can be 30 to 40", "good"), ("can be 5 to 15", "")])

    def test_unique(self):
        it = JUDGE.item(UNIQUE)
        self.assertTrue(it.corrupted)
        self.assertNotIn("Rivers of power coursed through their veins.", [l.text for l in it.lines])
        facts = ("Utility Belt", ["Has (1-2) [Charm] Slots", "+(20-40) to [Dexterity|Dexterity]", "Legacy of [LegacyOfRuby|Ruby]"], 5.5)
        (name, below, big, _), lines = JUDGE.card(it, lambda n, times=1: "440.0 div" if n == "Mageblood" else None, facts)
        self.assertEqual((name, big), ("Mageblood", "440.0 div"))
        self.assertIn("corrupted", below)
        self.assertIn("▲ 6% in 7 days" if round(5.5) == 6 else "▲ 5% in 7 days", below)
        dex = next(l for l in lines if "Dexterity" in l[0])
        self.assertAlmostEqual(dex[3], .9)

    def test_an_unidentified_unique_and_an_uncut_gem(self):
        it = JUDGE.item("Item Class: Belts\nRarity: Unique\nUtility Belt\n--------\nItem Level: 80\n--------\nUnidentified\n")
        (name, _, big, _), lines = JUDGE.card(it, lambda n, times=1: "440.0 div" if n == "Mageblood" else None, None, ["Mageblood", "Ingenuity"])
        self.assertEqual((name, big), ("Utility Belt", "Can be one of these:"))
        self.assertEqual([(l[0], l[4]) for l in lines], [("Mageblood", "440.0 div"), ("Ingenuity", "no price")])
        for text in ("Uncut Skill Gem\n--------\nLevel: 19", "Uncut Skill Gem (Level 19)"):
            self.assertEqual(JUDGE.item(f"Item Class: Uncut Skill Gems\nRarity: Currency\n{text}\n").base, "Uncut Skill Gem (Level 19)")

    def test_weapon_and_currency(self):
        it = JUDGE.item(BOW)
        self.assertEqual(it.base, "Warden Bow")
        self.assertEqual([round(x) for x in JUDGE.damage(it)], [84, 18, 102])
        (name, kind, big, _), lines = JUDGE.card(JUDGE.item(ORB), lambda n, times=1: f"{times * .5:g} ex" if n == "Chaos Orb" else None)
        self.assertEqual((name, kind, big), ("Chaos Orb", "Currency", "0.5 ex each · 6 ex for 12"))
        self.assertIn("Removes a random modifier", lines[0][0])

    def test_the_trade_link(self):
        url = JUDGE.trade_link(JUDGE.item(RING), "Conquerors of Wraeclast")
        self.assertTrue(url.startswith("https://www.pathofexile.com/trade2/search/poe2/Conquerors%20of%20Wraeclast?q="))
        ask = json.loads(unquote(url.split("?q=")[1]))["query"]
        self.assertEqual(ask["filters"]["type_filters"]["filters"]["category"]["option"], "accessory.ring")
        on = {f["id"]: f["value"]["min"] for f in ask["stats"][0]["filters"] if not f["disabled"]}
        self.assertEqual(on["pseudo.pseudo_total_elemental_resistance"], 55.2)
        self.assertEqual(on["pseudo.pseudo_total_life"], 123.2)
        ask = json.loads(unquote(JUDGE.trade_link(JUDGE.item(UNIQUE), "X").split("?q=")[1]))["query"]
        self.assertEqual((ask["name"], ask["type"]), ("Mageblood", "Utility Belt"))
        ask = json.loads(unquote(JUDGE.trade_link(JUDGE.item(WAYSTONE), "X").split("?q=")[1]))["query"]
        self.assertEqual(ask["filters"]["map_filters"]["filters"]["map_tier"], {"min": 15, "max": 15})

    def test_every_kind_of_base(self):
        """A best roll of every modifier of every base is recognised as the best tier."""
        f = FACTS.facts
        first = {}
        for name, (g, _) in f["affixes"]["bases"].items():
            first.setdefault(g, name)
        for g, name in first.items():
            for ladder in itemcheck.ladders(f, g)[::7]:
                best = ladder[0]
                lines = re.sub(r"\((-?[\d.]+)–(-?[\d.]+)\)", r"\2", itemcheck.spoken(best[4]))
                it = JUDGE.item(f"Item Class: {f['affixes']['groups'][g][0]}\nRarity: Rare\nX\n{name}\n--------\nItem Level: 84\n--------\n{lines}")
                self.assertTrue(any(l.tier for l in it.lines), (name, lines))


class WhereThePlayerIs(unittest.TestCase):
    def test_follows_the_log(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d, "LatestClient.txt")
            log.write_bytes(b'x [HTTP2] User agent: PoE poe2_production/tags/1.0.1 Windows x64\n1 [DEBUG Client 1] Generating level 10 area "G1_11" with seed 1\n')
            p = history.Place(log)
            self.assertTrue(p.read())
            self.assertEqual((p.code, p.level, p.version), ("G1_11", 10, "1.0.1"))
            self.assertFalse(p.read())
            with open(log, "ab") as f:
                f.write(b'2 [DEBUG Client 1] Generating level 79 area "MapRazedFields" with se')
            self.assertFalse(p.read())          # the line is not finished yet
            with open(log, "ab") as f:
                f.write(b"ed 2\n")
            self.assertTrue(p.read())
            self.assertEqual((p.code, p.level), ("MapRazedFields", 79))
            log.write_bytes(b'3 [DEBUG Client 1] Generating level 65 area "HideoutDivine" with seed 1\n')
            self.assertTrue(p.read())
            self.assertEqual(p.code, "HideoutDivine")


class TheApp(unittest.TestCase):
    """The whole app, without the game, the screen, the shortcuts or the internet."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        import overlay
        cls.overlay = overlay
        cls.log = Path(cls.dir.name, "LatestClient.txt")
        cls.log.write_bytes(b'PoE poe2_production/tags/1.0.1 W\n1 [DEBUG Client 1] Generating level 10 area "G1_11" with seed 1\n')
        cls.patches = [mock.patch.object(overlay, "STORE", Path(cls.dir.name)), mock.patch.object(overlay.Watcher, "start"), mock.patch.object(overlay.Watcher, "stop"),
                       mock.patch.object(overlay.HotKeys, "claim"), mock.patch.object(overlay.App, "refresh_prices"), mock.patch.object(overlay.App, "look_for_update"),
                       mock.patch.object(overlay.App, "refresh_uniques"), mock.patch.object(overlay.App, "_read_log"), mock.patch.object(history, "log_file", lambda: None),
                       mock.patch.object(overlay.screen, "cursor", lambda: (100, 100))]
        for p in cls.patches:
            p.start()
        cls.qt = overlay.QApplication.instance() or overlay.QApplication([])
        cls.app = overlay.App(cls.qt)
        cls.app.cfg["league"] = "Test"
        cls.app.book = book()
        cls.app.place = history.Place(cls.log)

    @classmethod
    def tearDownClass(cls):
        cls.app.steps.stop()
        for p in cls.patches:
            p.stop()

    def setUp(self):
        self.app.on_game((0, 0, 1920, 1080))

    def tearDown(self):
        if self.app.sheet_window:
            self.app.sheet_window.close()
        self.app.card.hide()

    def test_opens_where_the_player_is(self):
        self.app.toggle_sheet()
        w = self.app.sheet_window
        self.assertTrue(w.isVisible())
        self.assertEqual(w.page.id, "start")
        self.assertEqual(w.rows.rows[0].title, "Hunting Grounds")
        self.assertIn("1.0.1", w.foot)
        self.app.toggle_sheet()
        self.assertFalse(w.isVisible())
        with open(self.log, "ab") as f:
            f.write(b'2 [DEBUG Client 1] Generating level 75 area "Sanctum_1_Foyer_1" with seed 1\n')
        self.app.follow_player()
        self.app.toggle_sheet()
        self.assertEqual(w.page.id, "sekhemas")
        with open(self.log, "ab") as f:
            f.write(b'3 [DEBUG Client 1] Generating level 10 area "G1_11" with seed 1\n')
        self.app.follow_player()

    def test_every_page_can_be_shown(self):
        w = self.app.open_sheet()
        for name in [*FACTS.order, *(r.go for r in FACTS.pages["pools"].rows)]:
            w.go(name)
            self.assertTrue(w.rows.made, name)
            self.assertFalse(w.grab().isNull())

    def test_prices_are_live(self):
        w = self.app.open_sheet()
        w.go("bosses")
        drops = next(m for m in w.rows.made if m[2].title == "Drops")
        text = drops[3][-1][2].lay.text()
        self.assertTrue(text.startswith("Morior\u00a0Invictus") or text.startswith("Morior Invictus\u00a04.0\u00a0div"), text)
        w.go("omens")
        self.assertEqual([r.title for r in w.rows.rows[:2]], ["Omen of Light", "Omen of Whittling"])
        self.app.set_unit("chaos")
        self.assertEqual(self.app.cost("Omen of Light"), "1.3k c")
        self.app.set_unit("divine")

    def test_search_and_open(self):
        w = self.app.open_sheet()
        w.find.setText("aberration drops")
        w.fill()
        row = next(r for r in w.rows.rows if r.title == "Drops")
        w._pick(row)
        self.assertEqual((w.page.id, w.find.text()), ("bosses", ""))
        self.assertIs(w.rows.over[2], row)
        w.go_back()
        self.assertEqual(w.page.id, "start")

    def test_a_click_marks_a_modifier(self):
        w = self.app.open_sheet()
        w.go("waystones")
        row = next(r for r in w.rows.rows if r.mark == "MapMonsterPoisoning")
        w._pick(row)
        self.assertEqual(row.tag, "careful")
        saved = json.loads(Path(self.dir.name, "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["marks"], {"MapMonsterPoisoning": "careful"})

    def test_a_copied_item_gets_a_card(self):
        for text, title in ((WAYSTONE, "Blighted Passage"), (RING, "Doom Loop"), (ORB, "Chaos Orb"), (UNIQUE, "Mageblood"), (BOW, "Heavy Warden Bow of Mastery")):
            with mock.patch.object(self.qt.clipboard().__class__, "text", lambda *a: text):
                self.app.check_copied()
            self.assertTrue(self.app.card.isVisible(), title)
            self.assertEqual(self.app.card.head[0], title)
            self.assertFalse(self.app.card.grab().isNull())
        self.app.card.hide()
        with mock.patch.object(self.qt.clipboard().__class__, "text", lambda *a: "a private text"):
            self.app.check_copied()
        self.assertFalse(self.app.card.isVisible())

    def test_the_clipboard_is_not_read_away_from_the_game(self):
        self.app.on_game(None)
        with mock.patch.object(self.qt.clipboard().__class__, "text", side_effect=AssertionError("read")):
            self.app.on_copied()
            self.app.check_copied()

    def test_leaves_with_the_game_and_comes_back(self):
        w = self.app.open_sheet()
        with mock.patch.object(w.__class__, "isActiveWindow", lambda s: False):
            self.app.on_game(None)
            self.app.leave_sheet()
            self.assertFalse(w.isVisible())
        self.app.on_game((0, 0, 1920, 1080))
        self.assertTrue(w.isVisible())
        with mock.patch.object(w.__class__, "isActiveWindow", lambda s: True):     # typing into the search
            self.app.on_game(None)
            self.app.leave_sheet()
            self.assertTrue(w.isVisible())

    def test_tells_about_a_new_area(self):
        title, text = self.app.area_notice()
        self.assertEqual(title, "Hunting Grounds · level 10")
        self.assertIn("The Crowbell: 2 passive points", text)
        self.assertIn("supplies: Exalted Orb", text)
        with mock.patch.object(self.app.place, "code", "HideoutDivine"):
            self.assertIsNone(self.app.area_notice())

    def test_warns_after_a_patch(self):
        w = self.app.open_sheet()
        with mock.patch.object(self.app.place, "version", "1.0.2"):
            self.app.sheet_foot()
        self.assertTrue(w.foot_warn)
        self.assertIn("1.0.2", w.foot)
        self.app.sheet_foot()

    def test_fits_small_and_large_screens(self):
        for size in ((0, 0, 1280, 720), (0, 0, 2560, 1440), (0, 0, 3440, 1440), (100, 50, 3840, 2160)):
            self.app.on_game(size)
            w = self.app.open_sheet()
            g = w.geometry()
            self.assertGreaterEqual(g.x(), size[0])
            self.assertLessEqual(g.right(), size[0] + size[2])
            self.assertLessEqual(g.bottom(), size[1] + size[3])
            self.assertGreaterEqual(15 * w.s, 12)       # the letters stay readable
            w.close()


if __name__ == "__main__":
    unittest.main()
