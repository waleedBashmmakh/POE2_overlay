"""The cheat sheet: its facts, its pages and the search over all of them. No windows here.

The facts (data/sheet.json.gz) are read from the game's own files by tools/update_sheet.mjs, so they
belong to one version of the game. The advice (data/guide.txt) is written by hand. A page is a list of
rows; prices are filled in when a page is shown, so they are always the latest.
"""
import gzip
import json
import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

DATA = Path(__file__).parent / "data"
ITEM = re.compile(r"\{([^{}]+)\}")          # {Divine Orb} in a text: the item and its price
MARKS = ("good", "fine", "careful", "deadly")
# how the modifiers of a waystone feel to most characters; a click on the sheet changes one
DANGER = {
    "MapPlayerMaximumResists": "deadly", "MapMonstersElementalPenetration": "deadly", "MapMonsterCritIncrease": "deadly",
    "MapMonsterDamageAsChaos": "careful", "MapMonsterSpeedIncrease": "careful", "MapPlayerRecoveryRate": "careful",
    "MapMonsterDamageAsFire": "careful", "MapMonsterDamageAsCold": "careful", "MapMonsterDamageAsLightning": "careful",
    "MapMonsterDamageIncrease": "careful", "MapMonsterElementAilmentChance": "careful", "MapPlayerCooldownRecovery": "careful"}
WHY = {
    "MapPlayerMaximumResists": "every elemental hit hurts far more", "MapMonstersElementalPenetration": "hits ignore part of your resistance",
    "MapMonsterCritIncrease": "sudden big hits", "MapMonsterDamageAsChaos": "bad with low chaos resistance; chaos removes twice as much energy shield",
    "MapMonsterSpeedIncrease": "less time to react", "MapPlayerRecoveryRate": "leech, regeneration and recharge suffer",
    "MapMonsterElementAilmentChance": "more freezes, shocks and ignites", "MapPlayerCooldownRecovery": "bad if you rely on a cooldown",
    "MapPlayerFlaskChargeGain": "bad if you live on flasks", "MapMonstersCurseEffectOnSelf": "bad for curse builds",
    "MapMonstersBaseSelfCriticalMultiplier": "bad for critical hit builds", "MapMonsterElementalResistances": "bad for elemental builds",
    "MapMonsterStunAilmentThreshold": "bad if you freeze or stun to stay safe", "MapMonsterAccuracy": "bad for evasion",
    "MapMonsterArmourBreak": "bad for armour"}


# still traded, but the 1.0.0 patch notes say they can't be found any more
GONE = {"Omen of Chaotic Rarity", "Omen of Chaotic Quantity", "Omen of Chaotic Monsters", "Omen of Chaotic Effectiveness"}


@dataclass
class Row:
    title: str
    text: str = ""
    item: str = ""              # its price stands on the right,
    times: int = 1              # for this many
    value: str = ""             # or this does
    tag: str = ""               # a small coloured word: deadly, careful, good, new …
    head: bool = False          # a heading
    go: str = ""                # a click opens this page
    copy: str = ""              # a click copies this
    mark: str = ""              # a click changes the tag of this modifier
    page: str = ""              # filled in for the search,
    under: str = ""             # with the heading above the row

    @cached_property
    def low(self):
        return self.title.lower(), f"{self.title} {self.text} {self.value} {self.tag} {self.under}".lower().replace("{", "").replace("}", "")


@dataclass
class Page:
    id: str
    group: str
    title: str
    about: str = ""
    areas: str = ""             # opens by itself in areas that fit
    rows: list = field(default_factory=list)
    quiet: bool = False         # only found by searching, not in the list on the left


def plain(text):
    """A text of poe.ninja without the game's markup: [Key|shown]."""
    return re.sub(r"\[(?:[^\]|]*\|)?([^\]]*)\]", r"\1", text).replace("\n", ", ")


def facts():
    with gzip.open(DATA / "sheet.json.gz", "rt", encoding="utf-8") as f:
        return json.load(f)


class Sheet:
    def __init__(self, marks=None):
        self.facts = facts()
        self.marks = marks if marks is not None else {}     # modifier -> what the player thinks of it
        self.pages, self.order = {}, []
        self._read((DATA / "guide.txt").read_text(encoding="utf-8"))

    # ---------- the pages ----------
    def _read(self, text):
        page = None
        for n, line in enumerate(text.splitlines(), 1):
            line = line.rstrip()
            if not line or line.startswith("//"):
                continue
            sign, rest = line[0], line[1:].strip()
            if line.startswith("## "):
                page.rows.append(Row(line[3:], head=True))
            elif sign == "#":
                parts = [p.strip() for p in rest.split("|")]
                page = Page(*parts[:4])
                self.pages[page.id] = page
                self.order.append(page.id)
            elif sign == "!":
                page.areas = rest
            elif sign == "=":
                name, _, arg = rest.partition(" ")
                page.rows += getattr(self, "_" + name)(arg)
            elif sign == "-":
                parts = [p.strip() for p in rest.split("|")]
                title, text, right = (parts + ["", ""])[:3]
                row = Row(title, text)
                for word in right.split(";"):
                    key, _, val = word.strip().partition("=")
                    if key in ("go", "copy", "tag", "item"):
                        setattr(row, key, val)
                    elif word.strip():
                        row.value = word.strip()
                only = ITEM.fullmatch(title)
                if only:
                    row.title = row.item = only[1]
                page.rows.append(row)
            else:
                page.rows.append(Row("", line))
        for p in self.pages.values():
            under = ""
            for r in p.rows:
                under = r.title if r.head else under
                r.page, r.under = p.id, "" if r.head else under

    def _items(self, arg):
        """= items Ritual /Omen/ : tradeable items of one kind, dearest first when shown."""
        kind, _, rest = arg.partition("/")
        fit = re.compile(rest.rstrip("/")) if rest else None
        return [Row(n, ("No longer drops since 1.0. " if n in GONE else "") + t, item=n) for n, (k, t) in self.facts["items"].items() if k == kind.strip() and (not fit or fit.search(n))]

    def _waystone(self, _):
        rows = []
        for mod, name, kind, text, gives, _ in self.facts["waystone"]:
            why = WHY.get(mod, "")
            gives = ", ".join(self.short(g) for g in gives)
            rows.append(Row(text.replace("\n", ", "), f"{gives}" + (f". {why.capitalize()}." if why else ""), tag=self.mark(mod), mark=mod))
        return sorted(rows, key=lambda r: -MARKS.index(r.tag))

    @staticmethod
    def short(gives):
        """A reward of a waystone modifier in few words."""
        for a, b in (("more Waystones found in Area", "waystones"), ("more Rarity of Items found in this Area", "item rarity"),
                     ("more Pack size", "pack size"), ("more Effectiveness", "effectiveness"), ("more Magic and Rare Monsters", "magic and rare monsters"),
                     ("more chance of Monster Modifiers", "monster modifiers")):
            gives = gives.replace(a, b)
        n = re.search(r"[\d.]+%", gives)
        return f"+{n[0]} {re.sub(r'^.*?% ', '', gives)}" if n else gives

    def mark(self, mod):
        return self.marks.get(mod) or DANGER.get(mod, "fine")

    def next_mark(self, mod):
        now = MARKS[(MARKS.index(self.mark(mod)) + 1) % len(MARKS)]
        self.marks[mod] = now
        for p in self.pages.values():
            for r in p.rows:
                if r.mark == mod:
                    r.tag = now
                    r.__dict__.pop("low", None)
        return now

    def _tablets(self, _):
        rows, last = [], None
        for group, name, kind, text in sorted(self.facts["tablets"], key=lambda r: r[0]):
            if group != last:
                rows.append(Row(group if group.startswith("Any") else f"{group} Tablet", head=True))
                last = group
            rows.append(Row(text.replace("\n", ", "), "", value=kind))
        return rows

    def _chaos(self, _):
        bad = {"Reduced Recovery": "deadly", "Escalating Damage Taken": "deadly", "Volatile Fiends": "deadly", "Stalking Shade": "deadly",
               "Petrification Statues": "careful", "Enraged Bosses": "careful", "Impending Doom": "careful", "Reduced Resistances": "careful",
               "Monster Speed": "careful", "Wager of Ruin": "deadly", "Shielding Monsters": "good", "Burning Turrets": "good",
               "Shocking Turrets": "good", "Lethal Rare Monsters": "fine"}
        rows = []
        for name, steps in self.facts["chaos"]:
            text = steps[0] if len(set(steps)) == 1 else f"{steps[0]}\nAt its worst: {steps[-1]}"
            rows.append(Row(name, text.replace("  ", " "), tag=bad.get(name, "fine")))
        return sorted(rows, key=lambda r: -MARKS.index(r.tag))

    def _sekhemas(self, arg):
        return [Row(n, t.replace("\n", ". ")) for n, k, t in sorted(self.facts["sekhemas"]) if k == arg]

    def _rooms(self, _):
        return [Row(n, t) for n, t in self.facts["rooms"]]

    def _content(self, _):
        return [Row(n, t.replace("\\n", ". ").replace("\n", ". ")) for n, t in sorted(self.facts["content"])]

    def _atlas(self, arg):
        rows, last = [], None
        for tree, name, text in sorted(self.facts["atlas"], key=lambda r: (r[0] != "Core tree", r[0], r[1])):
            if arg and tree != arg:
                continue
            if tree != last and not arg:
                rows.append(Row(tree, head=True))
                last = tree
            rows.append(Row(name, text.replace("\n", ". ")))
        return rows

    def _instil(self, _):
        names = self.facts["emotions"]
        rows = []
        for name, text, how, only in self.facts["instil"]:
            parts = ", ".join("{" + names[i] + "}" for i in how)
            rows.append(Row(name, f"{text.replace(chr(10), '. ')}\n{parts}", tag="amulet only" if only else ""))
        return rows

    def _keystones(self, _):
        return [Row(n, t.replace("\n", ". ")) for n, t in self.facts["keystones"]]

    def _shapes(self, _):
        names, rows = self.facts["runes"], []
        for runes, what, count, level, low, high in self.facts["shapes"]:
            title = (f"{count}× " if count > 1 else "") + what + (f" (Level {level})" if level else "")
            text = " + ".join(names[i] for i in runes) if len(set(runes)) > 1 else f"{len(runes)}× {names[runes[0]]}"
            if high < 100:
                text += f"   (area level {low}–{high})"
            rows.append(Row(title, text, item=what, times=count))
        return rows

    def _rune_effects(self, _):
        words = dict(self.facts["words"])
        out = []
        for n in self.facts["runes"]:
            text = words.get(f"{n} Rune", "")
            if text:
                out.append(Row(n, ", ".join(t for t in text.split("\n")[1:] if t and not t.endswith("gain:") and not t.endswith("gains:"))))
        return out

    def _troops(self, arg):
        traits = self.facts["traits"]
        rows = []
        for name, side, tags, props, res, about in self.facts["troops"]:
            if side != arg:
                continue
            weak = [r.replace(" vulnerable", "") for r in res if "vulnerable" in r]
            hard = [r.replace(" resistant", "") for r in res if "resistant" in r]
            told = []
            for p in props:
                if p.startswith("Effective against"):
                    told.append(f"Double damage to {p.removeprefix('Effective against ').lower()}")
                elif p.endswith(" Damage"):         # the rules on top say what an element does
                    told.append(f"Deals {p.lower()}")
                elif p != "Grounded":               # it only repeats a resistance
                    told.append(f"{p}: {traits[p][0].lower()}{traits[p][1:]}" if p in traits else p)
            text = ". ".join(told) or about
            more = ". ".join(x for x in (f"Weak to {' and '.join(weak)}" if weak else "", f"Resists {' and '.join(hard)}" if hard and "esist" not in text else "") if x)
            rows.append(Row(name, text.rstrip(".") + (f". {more}." if more else "."), value=", ".join(tags)))
        return rows

    def _tiers(self, _):
        got = {}
        for name, level in self.facts["tiers"]:
            got.setdefault(re.sub("^(Greater|Perfect) ", "", name), {})[name.split()[0]] = level
        return [Row(base, f"Greater: only modifiers of level {t['Greater']} or higher.  Perfect: level {t['Perfect']} or higher.") for base, t in got.items()]

    def _bones(self, _):
        return [Row(n, self.facts["items"].get(n, ["", ""])[1], item=n, value=f"modifiers of level {low}+" if low else f"items up to level {high}" if high else "")
                for n, low, high in self.facts["bones"]]

    def _reforge(self, _):
        return [Row(f"3× {a}", f"makes 1× {b}", item=b) for a, b in self.facts["reforge"]]

    def _penalty(self, _):
        steps = self.facts["penalty"]
        return [Row(f"Area level {lv}" + (f" to {steps[i + 1][0] - 1}" if i + 1 < len(steps) else " and above"), "to all elemental resistances", value=f"{p}%" if p else "0%")
                for i, (lv, p) in enumerate(steps)]

    def _words(self, _):
        return [Row(term, text) for term, text in self.facts["words"]]

    def _gems(self, arg):
        return [Row(n, t.replace("\n", " "), item=n) for n, (k, t) in self.facts["gems"].items() if k == arg]

    def _bonuses(self, _):
        from mapreader import table
        rows = []
        for act, found in table()["acts"].items():
            rows.append(Row(f"Act {act}", head=True))
            rows += [Row(b["name"], b["area"], value=b["reward"]) for b in found]
        return rows

    def _search(self, _):
        """Filled in when the page is shown, because it depends on the player's marks."""
        return []

    def search_rows(self):
        strings = [("Waystones without deadly modifiers", stash_search(self), "Those you marked deadly are left dark."),
                   ("Waystones without deadly or careful ones", stash_search(self, ("deadly", "careful")), "Only the easy ones light up."),
                   ("Waystones you can still add to", '"rarity: (normal|magic)" "waystone"', "Normal and Magic."),
                   ("Tier 14 to 16 Waystones", '"tier 1[4-6]"', ""),
                   ("Tablets", '"class: tablet"', ""),
                   ("Items with an open desecrated modifier", '"desecrated (prefix|suffix)"', "Take them to the Well of Souls."),
                   ("Gear of item level 82 and up", '"item level: 8[2-9]"', "Good to craft on: every tier can come."),
                   ("Movement speed boots", '"[23]\\d% increased movement"', "20% or more."),
                   ("Any chaos resistance", '"to chaos res"', ""),
                   ("Fractured items", '"fractured"', "")]
        return [Row(name, f"{text}\n{about}".strip(), copy=text, value="copy") for name, text, about in strings if text]

    def _pool(self, _):
        """One click per kind of base: its page of modifiers is made when it is opened."""
        rows, seen = [], set()
        for i, (cls, tags, mods) in enumerate(self.facts["affixes"]["groups"]):
            name = self.pool_name(i)
            if name not in seen:
                seen.add(name)
                rows.append(Row(name, f"{len({self.facts['affixes']['mods'][m][3] for m in mods})} kinds of modifiers", go=f"pool:{i}"))
        return sorted(rows, key=lambda r: r.title)

    def pool_name(self, i):
        cls, tags, _ = self.facts["affixes"]["groups"][i]
        kinds = {"str": "Armour", "dex": "Evasion", "int": "Energy Shield"}
        tag = next((t for t in tags if t.endswith("_armour")), "")
        jewel = {"strjewel": "Ruby", "dexjewel": "Emerald", "intjewel": "Sapphire"}
        base = [n for n, (g, _) in self.facts["affixes"]["bases"].items() if g == i]
        if tag:
            return f"{cls} · {' and '.join(kinds[p] for p in tag.split('_')[:-1])}"
        if cls == "Jewels":
            return f"Jewels · {jewel[tags[0]] if len(tags) == 1 else base[0]}"
        same = sum(g[0] == cls for g in self.facts["affixes"]["groups"])
        return cls if same == 1 or len(base) > 5 else f"{cls} · {base[0]}" + (f" and {len(base) - 1} more" if len(base) > 1 else "")

    def pool(self, i):
        """What can be on one kind of base: the best tier of each modifier and the item level it needs."""
        import itemcheck
        rows = {"prefix": [], "suffix": []}
        for ladder in itemcheck.ladders(self.facts, i):
            best = ladder[0]
            rows[best[1]].append(Row(itemcheck.spoken(best[4]).replace("\n", ", "),
                                     "Item level " + ", ".join(f"T{n}: {m[2]}" for n, m in enumerate(ladder[:6], 1)) + (" …" if len(ladder) > 6 else ""),
                                     value=f"{len(ladder)} tier{'s' if len(ladder) > 1 else ''}"))
        page = Page(f"pool:{i}", "Crafting", self.pool_name(i), "The best tier of every modifier, and the item level each tier needs.")
        page.rows = [Row("Prefixes", head=True), *rows["prefix"], Row("Suffixes", head=True), *rows["suffix"]]
        return page

    def page(self, name):
        return self.pool(int(name[5:])) if name.startswith("pool:") else self.pages.get(name) or self.pages["start"]

    # ---------- the search ----------
    @cached_property
    def index(self):
        items = [Row(n, t, item=n, page="") for n, (_, t) in self.facts["items"].items()]
        return items + [r for p in self.pages.values() for r in p.rows if not r.head and (r.title or len(r.text) > 20)]

    def search(self, words, extra=(), limit=80):
        """Rows that hold every word, the best first. extra: rows that are not on a page, such as uniques."""
        parts = words.lower().split()
        if not parts:
            return []
        whole = " ".join(parts)
        found, seen = [], set()
        for r in [*self.index, *extra]:
            title, text = r.low
            if all(p in text for p in parts) and (title, r.text) not in seen:
                seen.add((title, r.text))
                rank = 0 if title == whole else 1 if title.startswith(whole) else 2 if re.search(rf"\b{re.escape(whole)}", title) else 3 if all(p in title for p in parts) else 4 if whole in text else 5
                found.append((rank, len(title), r))
        found.sort(key=lambda x: x[:2])
        return [r for *_, r in found[:limit]]

    # ---------- where the player is ----------
    def area(self, code):
        """(name, level, act, bosses) of an area by the name the log uses, or None."""
        a = self.facts["areas"].get(code)
        return tuple(a) if a else None

    def page_for(self, code, panel=None):
        """The page that helps right here. panel: what is open in the game, such as "temple" or a stash tab."""
        for name in (f"panel:{panel}" if panel else None, code):
            if name:
                for p in self.pages.values():
                    if p.areas and re.search(p.areas, name):
                        return p.id
        return "start"

    def penalty(self, level):
        return next((p for lv, p in reversed(self.facts["penalty"]) if level >= lv), 0)


def trend(change):
    """How a price moved in a week, in few words."""
    return "" if change is None or abs(change) < 1 else f"{'▲' if change > 0 else '▼'} {abs(change):.0f}% in 7 days"


def worth_rows(sheet, book):
    """Everything with a price, the dearest first."""
    items, gems = sheet.facts["items"], sheet.facts["gems"]

    def kind(n):
        return items[n][0] if n in items else "Lineage Support" if n in gems else "Vault key" if "Key" in n else ""
    return [Row(n, " · ".join(x for x in (kind(n), trend(book.trend.get(n)), "no longer drops" if n in GONE else "") if x), item=n)
            for n, d in sorted(book.divine.items(), key=lambda x: -x[1])]


def start_rows(sheet, code, level, me=None, bonuses=()):
    """The page about the place the player is in. code: the area's name in the log; level: the area's
    level there; me: the character from the log, or None; bonuses: rows of mapreader's table with a state."""
    rows, area = [], sheet.area(code) if code else None
    if not area:
        rows.append(Row("Enter an area", "and this page tells what is there."))
    else:
        name, own, act, bosses = area
        safe = re.match(r"Hideout|MapHideout", code) or re.search(r"_[Tt]own", code)
        level = level or own
        rows.append(Row(name, head=True))
        if not safe:
            facts = [f"Area level {level}"] + ([f"Tier {level - 64}"] if re.match(r"Map(?!Uber|Unique)", code) and 65 <= level <= 80 else [])
            if me:
                facts.append(f"you are level {me.level}")
            rows.append(Row("", " · ".join(facts)))
            if bosses:
                rows.append(Row("Boss" if len(bosses) == 1 else "Bosses", ", ".join(bosses)))
            took = sheet.penalty(level)
            if took:
                rows.append(Row("Resistances", f"{took}% to fire, cold and lightning at this level"))
            for state, bonus, reward in bonuses:
                rows.append(Row(bonus, reward, tag={"done": "have it", "open": "take it"}.get(state, "")))
            extra = next((r for r in sheet.pages["supplies"].rows if r.title.lower().removeprefix("the ") == name.lower().removeprefix("the ")), None)
            if extra and act < 7:
                rows.append(Row("Supplies", f"the first chest also gives: {extra.text}"))
        page = sheet.page_for(code)
        if page != "start":
            p = sheet.pages[page]
            rows += [Row("Helps here", head=True), Row(p.title, p.about, go=p.id)]
            rows += [r for r in p.rows if not r.head and r.title][:6]
    rows.append(Row("Often needed", head=True))
    for name in ("waystones", "bosses", "omens", "shapes", "instil", "craft", "worth"):
        p = sheet.pages[name]
        rows.append(Row(p.title, p.about, go=p.id))
    return rows


def stash_search(sheet, marks=("deadly",), room=250):
    """Text for the game's stash search that hides waystones with modifiers marked like this."""
    words = {"MapPlayerMaximumResists": "maximum player", "MapMonstersElementalPenetration": "penetrates", "MapMonsterCritIncrease": "critical hit chance",
             "MapMonsterDamageAsChaos": "extra chaos", "MapMonsterSpeedIncrease": "cast and movement", "MapPlayerRecoveryRate": "recovery rate of",
             "MapMonsterDamageAsFire": "extra fire", "MapMonsterDamageAsCold": "extra cold", "MapMonsterDamageAsLightning": "extra lightning",
             "MapMonsterDamageIncrease": "increased monster damage", "MapMonsterLifeIncrease": "more monster life", "MapMonsterElementalResistances": "monster elemental resist",
             "MapMonsterPoisoning": "to poison", "MapMonsterBleeding": "inflict bleeding", "MapMonsterStunAilmentThreshold": "ailment threshold",
             "MapMonsterArmourBreak": "break armour", "MapMonsterAccuracy": "accuracy", "MapMonsterStunBuildup": "stun buildup",
             "MapMonsterElementAilmentChance": "ailment application", "MapSpreadBurningGround": "ignited ground", "MapSpreadChilledGround": "chilled ground",
             "MapSpreadShockedGround": "shocked ground", "MapPlayerFlaskChargeGain": "flask charges", "MapPlayerCooldownRecovery": "cooldown recovery",
             "MapMonstersBaseSelfCriticalMultiplier": "extra damage from crit", "MapMonstersCurseEffectOnSelf": "effect of curses"}
    pick, long = [], 3
    for mod, *_ in sorted(sheet.facts["waystone"], key=lambda w: -MARKS.index(sheet.mark(w[0]))):
        w = words.get(mod)
        if w and sheet.mark(mod) in marks and long + len(w) + 1 <= room:
            pick.append(w)
            long += len(w) + 1
    return f'"!{"|".join(pick)}"' if pick else ""
