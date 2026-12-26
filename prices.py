"""Live prices from poe.ninja's currency exchange data. Read-only, no account, no key."""
import json
import re
import time
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
import urllib3.util.connection

BASE = "https://poe.ninja/poe2/api/"
KINDS = ("Currency", "Fragments", "Essences", "Runes", "Expedition", "Verisium", "Ritual", "Breach",
         "Delirium", "UncutGems", "SoulCores", "Idols", "LineageSupportGems", "Abyss", "Forgemarks")
UNIQUES = ("UniqueWeapons", "UniqueArmours", "UniqueAccessories", "UniqueFlasks", "UniqueCharms", "UniqueJewels",
           "UniqueSanctumRelics", "UniqueTablets")
SPECIAL = re.compile("Runeforged |Runemastered ")     # reworked copies, not what drops
UNITS = ("divine", "exalted", "chaos")
REFRESH = 600   # poe.ninja itself renews these pages every 10 minutes
# Some networks reset IPv6 connections to these sites; IPv4 works everywhere. This program only.
urllib3.util.connection.HAS_IPV6 = False
HEADERS = {"User-Agent": "poe2-stash-overlay"}


@dataclass
class Book:
    league: str
    when: float
    divine: dict = field(default_factory=dict)     # item name -> price in divines
    rates: dict = field(default_factory=dict)      # unit -> how many make one divine
    images: dict = field(default_factory=dict)
    trend: dict = field(default_factory=dict)      # item name -> change in 7 days, in percent

    def price(self, name, unit):
        d = self.divine.get(name)
        return None if d is None else d * self.rates[unit]


def _get(path, **params):
    r = requests.get(BASE + path, params=params, headers=HEADERS, timeout=15, allow_redirects=False)
    r.raise_for_status()
    return r.json()


def leagues():
    found = [l["name"] for l in _get("data/index-state")["economyLeagues"]]
    if not found:
        raise RuntimeError("poe.ninja lists no leagues")
    return found


def fetch(league):
    path = "economy/exchange/current/overview"
    # Currency carries the exchange rates, so it has to work; the others may be missing.
    pages = [_get(path, league=league, type="Currency")]

    def rest(kind):
        try:
            return _get(path, league=league, type=kind)
        except (requests.RequestException, ValueError):
            return None

    with ThreadPoolExecutor(4) as pool:
        pages += [p for p in pool.map(rest, KINDS[1:]) if p]
    return parse(league, pages)


def parse(league, pages):
    core = pages[0]["core"]
    # rates say how many of each unit one "primary" buys
    per_primary = {core["primary"]: 1.0, **core["rates"]}
    div = per_primary["divine"]
    book = Book(league, time.time())
    book.rates = {u: per_primary[u] / div for u in UNITS}
    for page in pages:
        names = {i["id"]: i for i in page["core"]["items"] + page["items"]}
        for line in page["lines"]:
            item = names.get(line["id"])
            if item and line.get("primaryValue"):
                book.divine[item["name"]] = line["primaryValue"] * div
                book.images[item["name"]] = item.get("image")
                book.trend[item["name"]] = (line.get("sparkline") or {}).get("totalChange")
    book.divine["Divine Orb"] = 1.0
    return book


def unique_pages(league):
    def page(kind):
        try:
            return _get("economy/stash/current/item/overview", league=league, type=kind)
        except (requests.RequestException, ValueError) as e:
            print("unique prices:", kind, type(e).__name__, getattr(e.response, "status_code", "") if hasattr(e, "response") else "")
            return None

    with ThreadPoolExecutor(3) as pool:
        pages = [p for p in pool.map(page, UNIQUES) if p]
    if not pages:
        raise RuntimeError("poe.ninja lists no uniques")
    return pages


def parse_uniques(pages):
    """name -> (lowest, highest price in divines, copies for sale). Corrupted copies are left out.
    The two prices differ when a unique comes in several versions."""
    found = {}
    for page in pages:
        core = page["core"]
        div = {core["primary"]: 1.0, **core["rates"]}["divine"]
        for line in page["lines"]:
            if line.get("corrupted") or not line.get("primaryValue") or SPECIAL.match(line["baseType"]):
                continue
            value, copies = line["primaryValue"] * div, line.get("listingCount", 0)
            low, high, n = found.get(line["name"], (value, value, 0))
            found[line["name"]] = (min(low, value), max(high, value), n + copies)
    return found


def unique_facts(pages):
    """name -> (base, [its modifiers with their ranges], change in 7 days). The version most for sale."""
    found, most = {}, {}
    for page in pages:
        for line in page["lines"]:
            copies = line.get("listingCount", 0)
            if SPECIAL.match(line["baseType"]) or line["name"] in most and most[line["name"]] >= copies:
                continue
            most[line["name"]] = copies
            found[line["name"]] = (line["baseType"], [m["text"] for k in ("implicitModifiers", "explicitModifiers") for m in line.get(k) or []],
                                   (line.get("sparkLine") or {}).get("totalChange"))
    return found


def save(book, path: Path):
    path.write_text(json.dumps({"league": book.league, "when": book.when, "divine": book.divine,
                                "rates": book.rates, "trend": book.trend}), encoding="utf-8")


def load(path: Path, league):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return Book(d["league"], d["when"], d["divine"], d["rates"], trend=d.get("trend", {})) if d["league"] == league else None
    except (OSError, ValueError, KeyError):
        return None


def show(value):
    """A price with one decimal; what is worth something but rounds to nothing says so."""
    if value is None:
        return "–"
    v = abs(value)
    if v >= 1000:
        return f"{value / 1000:.1f}k"
    return "0" if v == 0 else f"{value:.1f}" if v >= 0.05 else "<0.1"


def readable(divines, unit, rates):
    """(price, unit) for one piece, in Exalted Orbs where the chosen unit would only say "<0.1"."""
    value = divines * rates[unit]
    if 0 < value < 0.05 and rates["exalted"] > rates[unit]:
        return divines * rates["exalted"], "exalted"
    return value, unit
