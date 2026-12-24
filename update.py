"""Looks for a newer version, only in the GitHub repository the package was built in.

The build writes that address into the file UPDATE_FROM. A copy run from source has no such
file and never asks. The question carries nothing about you or your PC beyond what any
web request shows; nothing is counted or reported.
"""
import hashlib
import io
import re
import shutil
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import requests

import prices  # noqa: F401  (sets IPv4 for this program)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EVERY = 24 * 3600
LIMIT = 60_000_000      # an app.zip is a few MB
HEADERS = {"User-Agent": "poe2-stash-overlay"}


def _anonymous(request):
    """Keeps requests from adding a login it may find in the user's .netrc file."""
    return request


def version():
    return (HERE / "VERSION").read_text(encoding="ascii").strip()


def repository():
    """'owner/name', or None when this copy does not update itself."""
    try:
        name = (HERE / "UPDATE_FROM").read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        return None
    if HERE.name == "app" and (ROOT / "start.py").is_file() and re.fullmatch(r"[\w-]+/[\w-][\w.-]*", name, re.ASCII):
        return name
    return None


def _number(text):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", text)
    return tuple(map(int, m.groups())) if m else None


def newer(release, repo, now):
    """The part of GitHub's answer that matters, or None if there is nothing newer."""
    there, here = _number(release["tag_name"]), _number(now)
    if not there or there <= here:
        return None
    url = f"https://github.com/{repo}/releases/download/{release['tag_name']}/app.zip"
    for a in release["assets"]:
        digest = a.get("digest") or ""
        if a["browser_download_url"] == url and re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            return {"version": ".".join(map(str, there)), "url": url, "sha256": digest[7:]}
    return None


def check():
    """The newer version as a dict, or None."""
    repo = repository()
    if not repo:
        return None
    r = requests.get(f"https://api.github.com/repos/{repo}/releases/latest", headers=HEADERS, timeout=15,
                     allow_redirects=False, auth=_anonymous)
    if r.status_code == 404:
        return None         # no release yet
    if r.status_code != 200:
        raise RuntimeError(f"GitHub answered {r.status_code}")
    return newer(r.json(), repo, version())


def _get(url, hops=1):
    with requests.get(url, headers=HEADERS, timeout=30, allow_redirects=False, stream=True, auth=_anonymous) as r:
        if r.is_redirect and hops:      # GitHub keeps release files on its own file host
            to = urlsplit(r.headers["Location"])
            if to.scheme != "https" or not (to.hostname or "").endswith(".githubusercontent.com"):
                raise RuntimeError("the download points away from GitHub")
            return _get(r.headers["Location"], 0)
        if r.status_code != 200:
            raise RuntimeError(f"GitHub answered {r.status_code}")
        data = bytearray()
        for part in r.iter_content(1 << 16):
            data += part
            if len(data) > LIMIT:
                raise RuntimeError("the download is too large")
        return bytes(data)


def unpack(data, sha256, root):
    """Checks the zip and puts it in root/app.new, where start.py picks it up.

    Returns False when the new version needs the full package (other libraries).
    """
    if hashlib.sha256(data).hexdigest() != sha256:
        raise RuntimeError("the download is damaged")
    part, new = root / "app.part", root / "app.new"
    for d in (part, new):
        if d.exists():
            shutil.rmtree(d)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        base = part.resolve()
        for i in z.infolist():
            if ":" in i.filename or "\\" in i.orig_filename or not (base / i.filename).resolve().is_relative_to(base):
                raise RuntimeError("the download holds a bad path")
        if sum(i.file_size for i in z.infolist()) > 4 * LIMIT:
            raise RuntimeError("the download is too large")
        if z.read("requirements.txt") != (root / "runtime" / "requirements.txt").read_bytes():
            return False
        z.extractall(part)
    part.rename(new)
    return True


def download(found):
    return unpack(_get(found["url"]), found["sha256"], ROOT)
