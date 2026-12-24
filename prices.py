"""Live prices from poe.ninja's currency exchange data. Read-only, no account, no key."""
import json
import time
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
import urllib3.util.connection

BASE = "https://poe.ninja/poe2/api/"
KINDS = ("Currency", "Fragments", "Essences", "Runes", "Expedition", "Verisium", "Ritual", "Breach",
         "Delirium", "UncutGems", "SoulCores", "Idols", "LineageSupportGems", "Abyss")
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
    book.divine["Divine Orb"] = 1.0
    return book


def save(book, path: Path):
    path.write_text(json.dumps({"league": book.league, "when": book.when, "divine": book.divine,
                                "rates": book.rates}), encoding="utf-8")


def load(path: Path, league):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return Book(d["league"], d["when"], d["divine"], d["rates"]) if d["league"] == league else None
    except (OSError, ValueError, KeyError):
        return None


def show(value):
    """A price in as few characters as stay useful."""
    if value is None:
        return "–"
    v = abs(value)
    if v >= 10000:
        return f"{value / 1000:.0f}k"
    if v >= 1000:
        return f"{value / 1000:.1f}k"
    if v >= 100:
        return f"{value:.0f}"
    if v >= 10:
        return f"{value:.1f}"
    if v >= 1:
        return f"{value:.2f}"
    if v >= 0.01:
        return f"{value:.2f}" if v >= 0.1 else f"{value:.3f}"
    return "0" if v == 0 else f"{value:.4f}" if v >= 0.0001 else "<.0001"
