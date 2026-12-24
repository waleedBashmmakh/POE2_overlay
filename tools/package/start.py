"""Starts the app. A downloaded update (app.new) is put in place first; if it cannot start, the old one returns."""
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP, NEW, OLD = ROOT / "app", ROOT / "app.new", ROOT / "app.old"


def move(a, b):
    for _ in range(60):     # the version that is closing may still hold a file
        try:
            a.rename(b)
            return True
        except OSError:
            time.sleep(0.25)
    return False


if (NEW / "overlay.py").is_file():
    shutil.rmtree(OLD, ignore_errors=True)
    if not OLD.exists() and move(APP, OLD) and not move(NEW, APP):
        move(OLD, APP)
if not APP.exists() and OLD.exists():
    move(OLD, APP)

sys.path.insert(0, str(APP))
try:
    import overlay
except Exception:
    if not OLD.exists():
        raise
    shutil.rmtree(NEW, ignore_errors=True)
    if move(APP, NEW) and move(OLD, APP):
        shutil.rmtree(NEW, ignore_errors=True)
        subprocess.Popen([sys.executable, str(ROOT / "start.py")], cwd=ROOT)
    sys.exit(1)
sys.exit(overlay.main())
