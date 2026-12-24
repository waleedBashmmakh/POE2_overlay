# PoE2 Stash Overlay

Shows live prices on your Path of Exile 2 currency stash tabs, and proposes where to place the rooms of the Vaal temple. It works by looking at the screen.

## What it does

**Stash.** Open a special stash tab and every slot shows what the stack is worth and what one is worth. The bar under the tab shows the total, with buttons for Divine, Exalted and Chaos. The numbers change only when something in the tab changes, or when new prices arrive.

It knows these tabs: Currency, Essences, Delirium, Breach, Ritual, Expedition, Abyss, Fragments, Runes, Kalguuran Runes, Soul Cores, Idols and Ancient Augments. Ordinary grid tabs are not read.

**Temple.** Open the Temple Console and the whole proposed path appears on the board as small circles, with the icon of each room and its number. Gold circles are the cards to place now. Smaller ones come later and depend on the cards you draw. The proposal stays the same while you place its cards. It is worked out again after a map changed the temple, or if you place something else. "Open planner" opens the full planner, where you pick the strategy and enter your Atlas points once.

## Install and run

1. Download `PoE2-Stash-Overlay.zip` from the [latest release](../../releases/latest).
2. Unzip it to a folder of your own, for example in Documents. Nothing has to be installed.
3. Double-click `Start.cmd`. A tray icon appears; right-click it for the league, the options and Quit.

It needs 64-bit Windows 10 (version 2004) or 11, and the game in windowed or borderless mode. Windows may warn about a file from the internet, because the package is not signed.

| Keys (only while the game is in front) | |
|---|---|
| Ctrl+Alt+U | next currency |
| Ctrl+Alt+H | show or hide the slot prices |
| Ctrl+Alt+T | temple planner |

## What the marks mean

- An orange total with `≥`: some slots are covered, unreadable or have no price, so the real total is higher. Covered slots are counted once the tooltip is gone.
- `–` on a slot: poe.ninja has no price for it.
- The bar shows the league and the time of the prices. They are renewed every 10 minutes.

## Safety

- It takes a picture of the screen while the game is in front. Pictures stay in memory and are never saved or sent.
- It does not read the game's memory, open the game process, change game files, or send keys or clicks to the game.
- It needs no login and no administrator rights, and opens no port.
- There is no telemetry: nothing about you, your stash or your use of the app is collected or sent.
- It contacts two places only: `poe.ninja` for prices, and this GitHub repository to see if there is a newer version. The temple planner has no internet access.
- As with any web request, those sites see your IP address.
- Settings and the last prices are in `%LOCALAPPDATA%\poe2-stash-overlay`. Delete that folder to reset.

Grinding Gear Games does not approve any third-party tool. This project is not affiliated with or endorsed by Grinding Gear Games or poe.ninja. Game names and pictures belong to Grinding Gear Games.

## Updates

Once a day the app asks this repository for its latest release. If there is a newer one, the tray menu shows "Update to … and restart"; nothing is installed until you click it. "Look for updates once a day" in the same menu turns the question off.

## Run from source

Python 3.11 or newer on Windows. A copy run this way does not look for updates.

    pip install -r requirements.txt
    pythonw overlay.py

## Make a release

Put the new number in `VERSION`, commit, then push a tag with the same number:

    git tag v1.0.1
    git push origin v1.0.1

GitHub builds the package from the source, tells it which repository it came from, and publishes it.

## Files

| File | What it is |
|---|---|
| `overlay.py` | The app: overlay windows, tray, shortcuts |
| `watcher.py` | Looks at the screen and reports what is open |
| `reader.py` | Finds the tab and reads the stack sizes |
| `screen.py` | The Windows calls: screen picture, game window, shortcuts |
| `prices.py` | Prices from poe.ninja |
| `update.py` | Looks for a newer version in this repository |
| `temple.py`, `temple_bridge.js`, `temple_skin.css` | Run the temple planner and pass it the screen picture |
| `temple/` | [a-temple-solver](https://github.com/HonorCodes/a-temple-solver) by HonorCodes, commit `2e22ff1`, unmodified, MPL-2.0 (`temple/LICENSE`) |
| `data/` | Slot positions, and small pictures of the items and digits it has to recognise |
| `tests/` | `python -m unittest discover tests` (the tests that need screen pictures are skipped without them) |
| `tools/update_icons.py` | Run after a new league adds items |
| `tools/update_layouts.mjs` | Run if a patch moves the stash slots |
| `tools/update_glyphs.py` | Run if a patch changes the lettering |
| `tools/build.py`, `tools/package/` | Build the package |
