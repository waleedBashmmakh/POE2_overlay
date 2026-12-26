"""Builds the two release files in dist/:

    PoE2-Stash-Overlay.zip   everything, runs without installing anything
    app.zip                  only the app itself, for the update inside the app

    python tools/build.py [owner/name]      the repository to look for updates in
"""
import hashlib
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
OUT, DIST = SRC / "build" / "PoE2-Stash-Overlay", SRC / "dist"
PYTHON = "3.14.4"
PYTHON_SHA256 = "cda80a9b1e75c0f1b4f9872ca1b417f0d19bce32facc811aea9180e70fad5fb9"
APP = ["overlay.py", "crystals.py", "history.py", "itemcheck.py", "look.py", "mapreader.py", "prices.py", "reader.py", "screen.py", "sheet.py", "sheet_view.py", "temple.py", "tracker.py", "tracker_view.py", "uniques.py", "update.py", "watcher.py", "temple_bridge.js",
       "temple_skin.css", "README.md", "VERSION", "requirements.txt", "data", "temple"]
QT = {"Core", "Gui", "Widgets", "Network", "WebEngineCore", "WebEngineWidgets", "WebChannel", "WebChannelQuick", "Positioning",
      "PrintSupport", "Quick", "QuickWidgets", "Qml", "QmlModels", "QmlMeta", "QmlWorkerScript", "OpenGL", "OpenGLWidgets", "Svg"}


def python(runtime):
    kept = SRC / "build" / f"python-{PYTHON}.zip"
    if not kept.exists():
        url = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
        kept.write_bytes(urllib.request.urlopen(url, timeout=60).read())
    if hashlib.sha256(kept.read_bytes()).hexdigest() != PYTHON_SHA256:
        kept.unlink()
        raise SystemExit("the Python download is not the expected file")
    with zipfile.ZipFile(kept) as z:
        z.extractall(runtime)
    pth = next(runtime.glob("python*._pth"))
    pth.write_text(f"{pth.stem}.zip\n.\nLib\\site-packages\n", encoding="ascii")


def libraries(runtime):
    site = runtime / "Lib" / "site-packages"
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-deps", "--no-compile",
                    "--only-binary=:all:", "--platform=win_amd64", "--python-version=" + PYTHON.rsplit(".", 1)[0],
                    "--target", str(site), "-r", str(SRC / "requirements.txt")], check=True)
    shutil.copy(SRC / "requirements.txt", runtime)
    shutil.rmtree(site / "bin", ignore_errors=True)
    # Qt brings far more than this app uses
    qt = site / "PySide6"
    for name in ("qml", "metatypes", "typesystems", "include", "glue", "doc", "support", "scripts", "lib"):
        shutil.rmtree(qt / name, ignore_errors=True)
    for f in [*qt.glob("*.exe"), *qt.glob("*.lib"), *qt.glob("*.pyi"), *(qt / "translations").glob("*.qm"),
              *(qt / "resources").glob("*debug*")]:
        if f.name != "QtWebEngineProcess.exe":
            f.unlink()
    for f in [*qt.glob("Qt6*.dll"), *qt.glob("Qt*.pyd")]:
        if re.sub(r"^Qt6?", "", f.stem) not in QT:
            f.unlink()


def pack(folder, name, inside=""):
    with zipfile.ZipFile(DIST / name, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                # a fixed date: the zip says nothing about when or where it was made
                info = zipfile.ZipInfo(inside + f.relative_to(folder).as_posix(), (2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, f.read_bytes())
    print(name, f"{(DIST / name).stat().st_size / 1e6:.1f} MB")


def main():
    repo = sys.argv[1] if len(sys.argv) > 1 else ""
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.rmtree(DIST, ignore_errors=True)
    app, runtime = OUT / "app", OUT / "runtime"
    app.mkdir(parents=True)
    DIST.mkdir()
    for name in APP:
        if (SRC / name).is_dir():
            shutil.copytree(SRC / name, app / name, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy(SRC / name, app)
    if repo:
        (app / "UPDATE_FROM").write_text(repo, encoding="ascii")
    pack(app, "app.zip")
    python(runtime)
    libraries(runtime)
    for name in ("start.py", "Start.cmd"):
        shutil.copy(SRC / "tools" / "package" / name, OUT)
    pack(OUT, "PoE2-Stash-Overlay.zip", "PoE2-Stash-Overlay/")


main()
