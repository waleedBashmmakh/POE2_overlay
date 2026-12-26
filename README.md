# PoE2 Stash Overlay

Shows live prices on your Path of Exile 2 currency stash tabs, and proposes where to place the rooms of the Vaal temple. It works by looking at the screen.

## What it does

**Stash.** Open a special stash tab and every slot shows what the stack is worth. Point at a slot and the numbers under the game's own box make way, while a box beside the stash shows the price of one and what the item does. Empty slots get a blue frame and in blue the price of one, so you see what you do not own yet ("Mark items I don't own" in the tray menu turns it off). The bar under the tab shows the total, with buttons for Divine, Exalted and Chaos. The numbers change only when something in the tab changes, or when new prices arrive.

It knows these tabs: Currency, Essences, Delirium, Breach, Ritual, Expedition, Abyss, Fragments, Runes, Kalguuran Runes, Soul Cores, Idols and Ancient Augments. Ordinary grid tabs are not read.

**Tracker.** Every tab you open is remembered: what is in it and what it is worth. The bar under the stash shows the total of all tabs next to that of the open one, and the round $ button beside the X of the stash opens and closes a list of what each tab is worth. Press Ctrl+Alt+S for the total, one list of all your items from every tab, what this session brought in, a chart over time and a list of what changed. The session gain counts items at today's prices, so a price that moves is not a gain. A new session starts after 6 hours without opening the stash, or with "New session".

The tracker updates a tab when you open it. It leaves out the guild stash, items without a price, and tabs that are not on the list above. Two tabs of the same kind look alike to it, so keep one of each kind. It files everything under the league picked in the tray menu.

**Crystals.** Each temple run uses 6 Energised Crystals. The overlay reads the counter under Run Temple whenever the console is open and keeps a small line at the bottom of the screen: crystals, temple runs left, and how many more the next run needs. Crystals you pick up in maps are counted the next time you open the console.

**Reliquary Vault.** In the Temple Console, point at an Ancient Reliquary Vault. The unique it holds appears at the top left with its picture and the price of a normal copy that is not corrupted. The last three stay in view, so you can compare. Windows' own text reader reads the box; it works offline.

**Missing bonuses.** Open the campaign map (U). Every passive point or permanent bonus you can still take gets a ring, and a list beside the map shows all the bonuses of that act. It knows them by the symbols the game draws: in colour while you can take them, grey and crossed out once they are yours. Bosses with a bonus all look the same, so when only some of them are done the list says how many are left; point at a ringed symbol to see its name. A few bonuses have no symbol of their own (Yama, Omniphobia, the tattoos, the fish, the Beast) and are listed for you to check.

**What am I missing.** Ctrl+Alt+M lists the missing bonuses of all acts at once, for the character you played last. Passive points come from the log file the game writes (`logs/Client.txt`). That file does not mention buffs, so for those it uses the areas you never entered and what your campaign maps showed.

**Temple.** Open the Temple Console and the whole proposed path appears on the board as small circles, with the icon of each room and its number. Gold circles are the cards to place now. Smaller ones come later and depend on the cards you draw. The proposal stays the same while you place its cards. It is worked out again after a map changed the temple, or if you place something else. "Open planner" opens the full planner over the game, where you pick the strategy and enter your Atlas points once.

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
| Ctrl+Alt+S | stash tracker |
| Ctrl+Alt+R | read the temple again from nothing (also the Refresh button) |
| Ctrl+Alt+M | missing passive points and buffs |

## What the marks mean

- An orange total with `≥`: some slots are covered, unreadable or have no price, so the real total is higher. Covered slots are counted once the tooltip is gone.
- `–` on a slot: poe.ninja has no price for it.
- The bar shows the league and the time of the prices. They are renewed every 10 minutes.

## Safety

- It takes a picture of the screen while the game is in front. Pictures stay in memory and are never saved or sent.
- It reads one file of the game, its log. It looks only at the lines about areas, levels and passive points, skips chat, and sends nothing of it anywhere.
- The overlay is left out of screen shares and recordings. "Visible in screen share" in the tray menu changes that; share the whole screen then, because sharing only the game window never includes other windows.
- It does not read the game's memory, open the game process, change game files, or send keys or clicks to the game.
- It needs no login and no administrator rights, and opens no port.
- There is no telemetry: nothing about you, your stash or your use of the app is collected or sent.
- It contacts two places only: `poe.ninja` for prices, and this GitHub repository to see if there is a newer version. The temple planner has no internet access.
- As with any web request, those sites see your IP address.
- The tracker keeps item names, amounts and values in a file on your PC, never pictures. "Keep stash history" in the tray menu turns it off.
- Settings, the stash history and the last prices are in `%LOCALAPPDATA%\poe2-stash-overlay`. Delete that folder to reset.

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
| `history.py` | Reads passive points and visited areas from the game's log |
| `crystals.py` | Reads the console's crystal counter |
| `uniques.py` | Reads which unique a Reliquary Vault holds |
| `mapreader.py` | Finds the bonus symbols on the campaign map |
| `screen.py` | The Windows calls: screen picture, game window, shortcuts |
| `prices.py` | Prices from poe.ninja |
| `tracker.py`, `tracker_view.py` | The stash history and its window |
| `update.py` | Looks for a newer version in this repository |
| `temple.py`, `temple_bridge.js`, `temple_skin.css` | Run the temple planner and pass it the screen picture |
| `temple/` | [a-temple-solver](https://github.com/HonorCodes/a-temple-solver) by HonorCodes, commit `2e22ff1`, with one placement rule added in `engine.mjs`, MPL-2.0 (`temple/LICENSE`) |
| `data/` | Slot positions, the list of campaign bonuses, and small pictures of what it has to recognise |
| `tests/` | `python -m unittest discover tests` (the tests that need screen pictures are skipped without them) |
| `tools/update_icons.py` | Run after a new league adds items |
| `tools/update_layouts.mjs` | Run if a patch moves the stash slots |
| `tools/update_about.mjs` | Run if a patch changes what the items do |
| `tools/update_glyphs.py` | Run if a patch changes the lettering |
| `tools/update_map.mjs`, `tools/update_map_icons.py` | Run if a patch changes the map symbols |
| `tools/build.py`, `tools/package/` | Build the package |
