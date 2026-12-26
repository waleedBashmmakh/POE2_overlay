"""Explains an item from the text the game copies with Ctrl+C (or, with exact tiers, Ctrl+Alt+C).

Only text that begins like an item is looked at. Nothing is sent; the trade search is a link that opens
in the browser when it is clicked. No windows here.
"""
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from urllib.parse import quote

START = re.compile(r"Item Class: ")
NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?(?:\((-?[\d.]+)[-–](-?[\d.]+)\))?")
KIND = re.compile(r"\s*\((implicit|enchant|rune|crafted|fractured|desecrated|augmented|mutated|bonded|scourge|unscalable value)\)\s*$", re.I)
SIDE = re.compile(r"\b(Prefix|Suffix|Implicit|Enhancement)\b", re.I)       # in the game's line about a modifier:
TIER = re.compile(r"\((?:Tier|Rank): (\d+)")                                 # { Prefix Modifier "Virile" (Tier: 2) — Life }
CATEGORY = {     # what the trade site calls the class
    "Helmets": "armour.helmet", "Body Armours": "armour.chest", "Gloves": "armour.gloves", "Boots": "armour.boots", "Quivers": "armour.quiver",
    "Tower Shields": "armour.towershield", "Targes": "armour.targe", "Crest Shields": "armour.crestshield", "Bucklers": "armour.buckler", "Foci": "armour.focus",
    "Amulets": "accessory.amulet", "Rings": "accessory.ring", "Belts": "accessory.belt", "Jewels": "jewel", "Life Flasks": "flask.life", "Mana Flasks": "flask.mana",
    "Charms": "flask.charm", "Waystones": "map.waystone", "Tablet": "map.tablet", "Relics": "sanctum.relic", "One Hand Swords": "weapon.onesword",
    "Two Hand Swords": "weapon.twosword", "One Hand Axes": "weapon.oneaxe", "Two Hand Axes": "weapon.twoaxe", "One Hand Maces": "weapon.onemace",
    "Two Hand Maces": "weapon.twomace", "Spears": "weapon.spear", "Daggers": "weapon.dagger", "Claws": "weapon.claw", "Flails": "weapon.flail",
    "Quarterstaves": "weapon.warstaff", "Staves": "weapon.staff", "Wands": "weapon.wand", "Sceptres": "weapon.sceptre", "Bows": "weapon.bow",
    "Crossbows": "weapon.crossbow", "Traps": "weapon.trap", "Talismans": "weapon.talisman"}
ABOUT = re.compile(r"(Can (only )?be |Place |Right.click|Shift.click|Used |Take this|Travel |Give |This item|Note: |Bring |Attach |Socket |A stack of|Stack )")
LOCAL = ("armour.", "weapon.")      # on these, some numbers count for the item itself
MOST = {"Jewels": 2}                # prefixes, and as many suffixes, on a rare; 3 everywhere else


def key(line):
    """A line without its numbers, so it can be looked up: '+45 to maximum Life' -> '# to maximum life'."""
    return re.sub(r"\s+", " ", NUMBER.sub("#", line.replace("−", "-")).replace("+#", "#")).strip().lower()


def numbers(line):
    return [float(re.match(r"[+-]?\d+(?:\.\d+)?", m[0])[0]) for m in NUMBER.finditer(line.replace("−", "-"))]


def shown(line):
    """The line as a player reads it, and how high its numbers are if the game gave their ranges."""
    highs = []
    for m in NUMBER.finditer(line):
        if m[1] and float(m[1]) != float(m[2]):
            v, low, high = float(re.match(r"[+-]?[\d.]+", m[0])[0]), float(m[1]), float(m[2])
            highs.append(min(1, max(0, (v - low) / (high - low))))
    return re.sub(r"(\d)\(-?[\d.]+[-–]-?[\d.]+\)", r"\1", line), sum(highs) / len(highs) if highs else -1


def spoken(parts):
    """Modifier parts [[sentence with #, [[low, high], …]], …] as text with their ranges."""
    out = []
    for text, ranges in parts:
        left = iter(ranges)

        def fill(_):
            r = next(left, None)
            if r is None or r[0] == r[1]:
                return "#" if r is None else f"{r[0]:g}"
            return f"-({-r[1]:g}–{-r[0]:g})" if r[1] < 0 else f"({r[0]:g}–{r[1]:g})"
        out.append(re.sub("#", fill, text))
    return "\n".join(out)


def ladders(facts, group):
    """The modifiers of one kind of base, each as its tiers, the best first."""
    a, steps = facts["affixes"], defaultdict(list)
    for i in a["groups"][group][2]:
        m = a["mods"][i]
        steps[(m[1], m[3], tuple(p[0] for p in m[4]))].append(m)
    return [sorted(s, key=lambda m: -m[2]) for s in steps.values()]


@dataclass
class Line:
    text: str
    kind: str = ""              # implicit, rune …; empty for an ordinary modifier
    side: str = ""              # prefix or suffix, when known
    tier: int = 0
    of: int = 0
    best: str = ""              # the range of the best tier
    sure: bool = False          # the game itself named the tier
    note: str = ""
    tag: str = ""               # good, careful, deadly
    roll: float = -1            # 0 to 1, how high the number is in its range


@dataclass
class Item:
    cls: str
    rarity: str
    name: str
    base: str
    props: dict = field(default_factory=dict)
    lines: list = field(default_factory=list)
    level: int = 0
    corrupted: bool = False
    unidentified: bool = False
    fractured: bool = False


def parse(text, bases=()):
    """The item in a copied text, or None if it is not one. bases: known names, for magic items."""
    text = text.replace("\r", "")
    if not START.match(text):
        return None
    parts = [[l.strip() for l in p.strip("\n").split("\n") if l.strip()] for p in re.split(r"\n-{5,}\n?", text)]
    parts = [p for p in parts if p]
    head, names = {}, []
    for l in parts[0]:
        k, sep, v = l.partition(": ")
        if sep and k in ("Item Class", "Rarity"):
            head[k] = v
        elif not re.match("You cannot use this item", l):
            names.append(re.sub(r"^Superior ", "", l))
    if not names:
        return None
    it = Item(head.get("Item Class", ""), head.get("Rarity", ""), names[0], names[-1])
    level = re.search(r"^Level: (\d+)", text, re.M)
    if it.name.startswith("Uncut ") and "(" not in it.name and level:
        it.name = it.base = f"{it.name} (Level {level[1]})"
    if len(names) == 1 and it.rarity == "Magic":
        kind = re.search(r"\w+ Tablet|Waystone \(Tier \d+\)", it.name)
        it.base = kind[0] if kind else max((b for b in bases if b in it.name), key=len, default=it.name)
    seen_level = False
    pending = None
    body = parts[1:]
    # the last lines of a unique are a story, not modifiers
    told = [p for p in body if p and p[0] not in ("Corrupted", "Twice Corrupted", "Mirrored", "Unidentified")]
    after = next((i for i, p in enumerate(told) if any(l.startswith("Item Level") for l in p)), len(told))
    if it.rarity == "Unique" and len(told) > after + 2 and not re.search(r"\d|\{", " ".join(told[-1])):
        body = [p for p in body if p is not told[-1]]
    for part in body:
        if part[0] == "Corrupted" or "Corrupted" in part and len(part) == 1:
            it.corrupted = True
            continue
        for l in part:
            if l in ("Corrupted", "Twice Corrupted"):
                it.corrupted = True
            elif l == "Unidentified":
                it.unidentified = True
            elif l == "Fractured Item":
                it.fractured = True
            elif l.startswith("{"):
                m, n = SIDE.search(l), TIER.search(l)
                side = m[1].lower() if m else ""
                pending = {"side": side if side in ("prefix", "suffix") else "", "tier": int(n[1]) if n else 0,
                           "kind": {"implicit": "implicit", "enhancement": "enchant"}.get(side, "")}
            elif (m := re.match(r"([A-Z][\w' ]{2,40}): (.+)$", l)) and not pending and not re.match(r"(Grants Skill|Allocates)", l):
                it.props[m[1]] = KIND.sub("", m[2])
                if m[1] == "Item Level":
                    it.level, seen_level = int(re.search(r"\d+", m[2])[0]), True
            elif m := re.match(r"Requires:? Level (\d+)", l):
                it.props["Level"] = m[1]
            elif l == "Mirrored" or ABOUT.match(l) and not pending:
                continue
            else:
                kind = KIND.search(l)
                plain = KIND.sub("", l)
                if pending is None and not kind and not seen_level:
                    continue        # a description, not a modifier
                plain, roll = shown(plain)
                line = Line(plain, roll=roll, kind=kind[1].lower() if kind and kind[1].lower() not in ("augmented", "unscalable value") else pending["kind"] if pending else "")
                if pending:
                    line.side, line.tier, line.sure = pending["side"], pending["tier"], bool(pending["tier"])
                it.lines.append(line)
        pending = None
    return it


class Judge:
    """Knows what the game's modifiers can be, and says how good those of an item are."""

    def __init__(self, sheet):
        self.sheet, self.facts = sheet, sheet.facts
        self.tables = {}
        self.way = [([key(t) for t in texts], mod, gives) for mod, _, _, _, gives, texts in self.facts["waystone"]]
        self.rewards = re.compile(r"more (waystones found|rarity of items|pack size|effectiveness|magic and rare|chance of monster)", re.I)
        self.tablet = [(g, spoken_key(t), t) for g, _, _, t in self.facts["tablets"]]

    def item(self, text):
        it = parse(text, self.facts["affixes"]["bases"])
        if not it:
            return None
        if it.cls == "Waystones":
            self._waystone(it)
        elif it.cls == "Tablet":
            self._tablet(it)
        elif it.base in self.facts["affixes"]["bases"] and it.rarity in ("Magic", "Rare", "Normal"):
            self._gear(it)
        return it

    def _table(self, group):
        if group not in self.tables:
            t = defaultdict(list)
            for ladder in ladders(self.facts, group):
                for n, m in enumerate(ladder, 1):
                    for part in m[4]:
                        t[key(part[0])].append((m, part, n, len(ladder), ladder[0]))
            self.tables[group] = t
        return self.tables[group]

    @staticmethod
    def _within(values, part):
        """The numbers of a line against the ranges of a modifier; how high they are, or None if outside."""
        text, ranges = part
        # numbers that are always the same are part of the sentence, not of the ranges
        fixed = [x for x in re.findall(r"#|\d+(?:\.\d+)?", text)]
        if len(values) != len(fixed):
            return None
        left, highs = iter(ranges), []
        for v, f in zip(values, fixed):
            if f != "#":
                if float(f) != abs(v):
                    return None
                continue
            low, high = next(left, (v, v))
            if not min(abs(low), abs(high)) - .01 <= abs(v) <= max(abs(low), abs(high)) + .01:
                return None
            if high != low:
                highs.append((abs(v) - min(abs(low), abs(high))) / abs(high - low))
        return sum(highs) / len(highs) if highs else 1.0

    def _gear(self, it):
        group, _ = self.facts["affixes"]["bases"][it.base]
        table = self._table(group)
        have = {key(l.text) for l in it.lines}
        for l in it.lines:
            if l.kind in ("implicit", "rune", "enchant", "bonded"):
                continue
            fits = []
            for m, part, n, of, best in table.get(key(l.text), []):
                roll = self._within(numbers(l.text), part)
                if l.side and m[1] != l.side:
                    continue
                whole = all(key(p[0]) in have for p in m[4])
                if l.sure and n == l.tier and whole:
                    fits.append((0, len(m[4]), m, part, n, of, best, roll if roll is not None else -1))
                elif not l.sure and roll is not None and whole:
                    fits.append((1, len(m[4]), m, part, n, of, best, roll))
            if fits:
                _, _, m, part, n, of, best, roll = min(fits, key=lambda f: (f[0], f[1], f[4]))
                both = not l.sure and len({f[2][1] for f in fits}) > 1      # there is a prefix and a suffix like this
                l.side, l.tier, l.of, l.roll = "" if both else m[1], l.tier or n, of, roll if roll >= 0 else l.roll
                top = next((p for p in best[4] if p[0] == part[0]), part)
                l.best = spoken([top])
                l.note = "the best tier" if l.tier == 1 else f"best: {l.best}" + (f", needs item level {best[2]}" if best[2] > it.level else "")
                l.tag = "good" if l.tier <= max(1, round(of * .25)) else "careful" if l.tier > max(2, of * .6) else ""
            elif table.get(key(l.text)):
                l.note = "two modifiers together, or a special one"

    def _waystone(self, it):
        from sheet import WHY
        for l in it.lines:
            k = key(l.text)
            mod = next((m for keys, m, _ in self.way if k in keys), None)
            if mod:
                l.tag, l.note = self.sheet.mark(mod), WHY.get(mod, "")
            elif self.rewards.search(l.text):
                l.kind = "reward"
        order = ["deadly", "careful", "fine", "good", ""]
        it.lines.sort(key=lambda l: (l.kind != "", order.index(l.tag) if l.tag in order else 4))

    def _tablet(self, it):
        for l in it.lines:
            for group, k, text in self.tablet:
                if k == key(l.text):
                    l.best = text
                    lo_hi = re.search(r"\((-?[\d.]+)–(-?[\d.]+)\)", text)
                    v = numbers(l.text)
                    if lo_hi and v:
                        low, high = sorted(abs(float(x)) for x in lo_hi.groups())
                        l.roll = (abs(v[0]) - low) / (high - low) if high > low else 1
                        l.note = f"can be {lo_hi[1]} to {lo_hi[2]}"
                        l.tag = "good" if l.roll >= .75 else ""
                    break

    def unique_rolls(self, it, texts):
        """texts: the modifiers of the unique as poe.ninja lists them, '(20-30)% increased …'."""
        known = {}
        for t in texts:
            t = re.sub(r"\[([^\]|]*\|)?([^\]]*)\]", r"\2", t)
            for one in t.split("\n"):
                known[spoken_key(one)] = one
        for l in it.lines:
            t = known.get(key(l.text))
            ranges = re.findall(r"\((-?[\d.]+)[-–](-?[\d.]+)\)", t or "")
            if not ranges:
                continue
            marks = [m[0] for m in re.finditer(r"\(-?[\d.]+[-–]-?[\d.]+\)|\d+(?:\.\d+)?", t)]
            got = []
            for v, m in zip(numbers(l.text), marks):
                r = re.match(r"\((-?[\d.]+)[-–](-?[\d.]+)\)", m)
                if r and float(r[1]) != float(r[2]):
                    low, high = float(r[1]), float(r[2])
                    got.append((v - low) / (high - low))
            if got:
                l.roll = min(1, max(0, sum(got) / len(got)))
                l.note = "can be " + " and ".join(f"{a} to {b}" for a, b in ranges)
                l.tag = "good" if l.roll >= .8 else "careful" if l.roll <= .2 else ""

    # ---------- sums ----------
    def open_sides(self, it):
        """(free prefixes, free suffixes) of a rare or magic item, or None when that is not certain."""
        if it.rarity not in ("Rare", "Magic") or it.corrupted or it.unidentified or it.base not in self.facts["affixes"]["bases"]:
            return None
        mods = [l for l in it.lines if l.kind not in ("implicit", "rune", "enchant", "bonded")]
        if not mods or any(not l.side for l in mods):
            return None
        most = 1 if it.rarity == "Magic" else MOST.get(it.cls, 3)
        group = self.facts["affixes"]["bases"][it.base][0]
        used = {"prefix": 0, "suffix": 0}
        left = list(mods)
        while left:             # a modifier with two lines counts once
            l = left.pop(0)
            used[l.side] += 1
            for m, part, n, *_ in self._table(group).get(key(l.text), []):
                if m[1] == l.side and n == l.tier and len(m[4]) > 1 and self._within(numbers(l.text), part) is not None:
                    for p in m[4]:
                        other = next((o for o in left if key(o.text) == key(p[0]) and o.side == l.side and o.tier == l.tier), None)
                        if other:
                            left.remove(other)
                    break
        free = most - used["prefix"], most - used["suffix"]
        return free if min(free) >= 0 else None

    @staticmethod
    def damage(it):
        """(physical, elemental and chaos, all) damage per second of a weapon, or None."""
        aps = re.search(r"[\d.]+", it.props.get("Attacks per Second", ""))
        if not aps:
            return None

        def mean(text):
            return sum((float(a) + float(b)) / 2 for a, b in re.findall(r"(\d+)[-–](\d+)", text))
        phys = mean(it.props.get("Physical Damage", ""))
        other = sum(mean(v) for k, v in it.props.items() if re.match(r"(Elemental|Fire|Cold|Lightning|Chaos) Damage", k))
        speed = float(aps[0])
        return phys * speed, other * speed, (phys + other) * speed

    @staticmethod
    def totals(it):
        """Life and resistances over all lines: [(name, amount)]."""
        out = defaultdict(float)
        for l in it.lines:
            k, v = key(l.text), numbers(l.text)
            if not v:
                continue
            if k == "# to maximum life":
                out["life"] += v[0]
            m = re.fullmatch(r"#% to (.+) resistances?", k)
            if m:
                for kind in ("fire", "cold", "lightning"):
                    if kind in m[1] or "all elemental" in m[1]:
                        out["elemental"] += v[0]
                if "chaos" in m[1]:
                    out["chaos"] += v[0]
        return dict(out)

    # ---------- the card ----------
    def card(self, it, price, facts=None, others=()):
        """What to show: ((title, below, big, tag), [(text, note, tag, roll, small word)]).
        price: name -> text or None; facts: (base, modifiers, change in 7 days) of a unique;
        others: all uniques on this base, for one that is not identified yet."""
        from sheet import trend
        lines, big, tag = [], "", ""
        below = it.base if it.base != it.name else it.cls
        stack = re.match(r"([\d.,]+)", it.props.get("Stack Size", ""))
        about = self.facts["items"].get(it.base) or self.facts["gems"].get(it.base)
        if it.rarity == "Unique" and it.unidentified:
            big = "Can be one of these:" if len(others) > 1 else "It is this one:" if others else "Not identified"
            lines = [(n, "", "", -1, price(n) or "no price") for n in others[:12]]
        elif it.rarity == "Unique":
            if facts:
                self.unique_rolls(it, facts[1])
            big = price(it.name) or "No price on poe.ninja"
            below += "".join(f" · {x}" for x in ("corrupted; the price is for a normal copy" if it.corrupted else "", trend(facts[2]) if facts else "") if x)
        elif it.cls == "Waystones":
            bad = [sum(l.tag == t for l in it.lines) for t in ("deadly", "careful")]
            big, tag = ((f"{bad[0]} deadly modifier{'s' if bad[0] > 1 else ''}", "deadly") if bad[0] else
                        ("Take care", "careful") if bad[1] > 1 else ("Not identified", "careful") if it.unidentified else ("Easy by your marks", "good"))
            below = " · ".join([it.base] + [f"{k} {v}" for k, v in it.props.items() if k in ("Revives Available", "Waystone Drop Chance", "Monster Pack Size", "Item Rarity", "Monster Effectiveness", "Magic Monsters", "Rare Monsters")])
        elif it.base in self.facts["affixes"]["bases"]:
            group = self.facts["affixes"]["bases"][it.base][0]
            below += f" · item level {it.level}"
            if it.rarity == "Normal" or it.unidentified:
                need = max((lad[0][2] for lad in ladders(self.facts, group)), default=0)
                big = "Every tier can come" if it.level >= need else f"Best tiers need item level {need}"
                tag = "good" if it.level >= need else ""
            else:
                strong = sum(l.tag == "good" for l in it.lines if l.tier)
                big = f"{strong} strong modifier{'s' if strong > 1 else ''}" if strong else "Nothing strong on it"
                tag = "good" if strong >= 3 else "" if strong else "careful"
                free = self.open_sides(it)
                if free is not None:
                    below += " · full" if not any(free) else " · free: " + " and ".join(f"{n} {w}{'es' if w == 'prefix' and n > 1 else 's' if n > 1 else ''}" for n, w in zip(free, ("prefix", "suffix")) if n)
                sums = self.totals(it)
                told = [f"{sums[k]:.0f} {n}" for k, n in (("life", "life"), ("elemental", "elemental resistance"), ("chaos", "chaos resistance")) if sums.get(k)]
                dps = self.damage(it)
                if dps:
                    told.insert(0, f"{dps[2]:.0f} damage per second" + (f" ({dps[0]:.0f} physical, {dps[1]:.0f} other)" if dps[0] and dps[1] else ""))
                if told:
                    lines.append(("Together: " + ", ".join(told), "", "", -1, ""))
        elif it.cls == "Tablet":
            top = sum(l.roll >= .75 for l in it.lines)
            big, tag = f"{top} high roll{'s' if top != 1 else ''}", "good" if top else ""
        else:
            count = float(stack[1].replace(",", "")) if stack else 1
            one = price(it.base) or price(it.name)
            big = f"{one}" + (f" each · {price(it.base, count)} for {count:.0f}" if one and count > 1 and price(it.base) else "") if one else "No price on poe.ninja"
            if about:
                return (it.base, about[0], big, tag), [(about[1], "", "", -1, "")]
            return (it.name, below, big, tag), []
        for l in it.lines:
            if l.kind == "reward" or it.cls == "Tablet" and not l.note:
                continue
            word = l.tag if it.cls == "Waystones" else f"T{l.tier} of {l.of}" if l.tier and l.of else f"T{l.tier}" if l.tier else l.kind
            lines.append((l.text, l.note, l.tag, l.roll, word))
        return (it.name, below, big, tag), lines

    # ---------- the trade site ----------
    def trade_link(self, it, league):
        """A search on the official trade site for items like this one."""
        ask = {"status": {"option": "available"}, "filters": {}}
        if it.rarity == "Unique":
            ask["name"], ask["type"] = it.name, it.base
        elif it.cls in CATEGORY:
            kind = {"category": {"option": CATEGORY[it.cls]}}
            if it.rarity != "Normal":
                kind["rarity"] = {"option": "nonunique"}
            else:
                ask["type"] = it.base
                kind["ilvl"] = {"min": it.level}
            ask["filters"]["type_filters"] = {"filters": kind}
        else:
            ask["type"] = it.base
        ids, wanted, used = self.facts["trade"], [], set()
        if it.rarity in ("Rare", "Magic") and it.cls in CATEGORY:
            sums = self.totals(it)
            for name, pseudo in (("elemental", "# total elemental resistance"), ("chaos", "#% total to chaos resistance"), ("life", "# total maximum life")):
                found = next((i for t, i in ids["pseudo"].items() if t.lower().replace("#%", "#") == pseudo.replace("#%", "#")), None)
                if sums.get(name) and found:
                    wanted.append((f"pseudo.{found}", sums[name] * .85, True))
                    used.add(name)
            by_key = self._trade_keys()
            ranked = sorted((l for l in it.lines if l.kind not in ("rune", "enchant", "implicit", "reward")), key=lambda l: (l.tag != "good", l.tier or 99))
            for l in ranked:
                k = key(l.text)
                if ("resistance" in k and re.fullmatch(r"#% to .+ resistances?", k)) or k == "# to maximum life":
                    continue
                local = f"{k} (local)" if CATEGORY[it.cls].startswith(LOCAL) else None
                found = by_key.get(local) or by_key.get(k)
                if found and found not in used:
                    used.add(found)
                    v = numbers(l.text)
                    # the best few count; the rest are there to be switched on
                    wanted.append((f"explicit.{found}", (sum(v) / len(v)) * .9 if v else None, len(wanted) < 4 and it.cls != "Waystones"))
        if it.cls == "Waystones" and (tier := re.search(r"\d+", it.props.get("Waystone Tier", "") or it.base)):
            ask["filters"]["map_filters"] = {"filters": {"map_tier": {"min": int(tier[0]), "max": int(tier[0])}}}
        ask["stats"] = [{"type": "and", "filters": [{"id": i, "disabled": not on, **({"value": {"min": round(v, 1)}} if v is not None and v > 0 else {})} for i, v, on in wanted]}]
        body = json.dumps({"query": ask, "sort": {"price": "asc"}}, separators=(",", ":"))
        return f"https://www.pathofexile.com/trade2/search/poe2/{quote(league)}?q={quote(body)}"

    def _trade_keys(self):
        if "trade" not in self.tables:
            self.tables["trade"] = {re.sub(r"\s+", " ", re.sub(r"\d+(?:\.\d+)?", "#", t)).strip().lower(): i for t, i in self.facts["trade"]["explicit"].items()}
        return self.tables["trade"]


def spoken_key(text):
    """The key of a text that shows ranges: '(20–30)% increased …' -> '#% increased …'."""
    return key(re.sub(r"\(-?[\d.]+[-–]-?[\d.]+\)", "#", text).replace("+#", "#"))
