"""Hosts the Temple Solver page (folder temple/, MPL-2.0, unmodified) in a sealed web view.

The page is served from disk through a private scheme. Every network request is refused,
so nothing it sees can leave the PC.
"""
import json
import os
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QUrl, Signal
from PySide6.QtWebEngineCore import (QWebEnginePage, QWebEngineProfile, QWebEngineScript,
                                     QWebEngineUrlRequestInterceptor, QWebEngineUrlRequestInfo,
                                     QWebEngineUrlRequestJob, QWebEngineUrlScheme,
                                     QWebEngineUrlSchemeHandler)

HERE = Path(__file__).parent
ROOT = (HERE / "temple").resolve()
SCHEME = b"temple"
MARK = "POE2OVERLAY "


def register_scheme():
    """Has to run before the QApplication is created."""
    # The request filter below does not see WebRTC or preconnects, so the engine as a whole
    # is also pointed at a proxy that does not exist. The private scheme does not need one.
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join((
        "--proxy-server=127.0.0.1:9", "--proxy-bypass-list=<-loopback>",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--dns-prefetch-disable",
        # the page works without being seen; do not slow it down for that
        "--disable-background-timer-throttling", "--disable-renderer-backgrounding"))
    s = QWebEngineUrlScheme(SCHEME)
    s.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    F = QWebEngineUrlScheme.Flag
    s.setFlags(F.SecureScheme | F.LocalAccessAllowed | F.CorsEnabled | F.FetchApiAllowed | F.ContentSecurityPolicyIgnored)
    QWebEngineUrlScheme.registerScheme(s)


class _Files(QWebEngineUrlSchemeHandler):
    TYPES = {".mjs": b"text/javascript", ".js": b"text/javascript", ".html": b"text/html",
             ".css": b"text/css", ".svg": b"image/svg+xml", ".webp": b"image/webp", ".png": b"image/png"}

    shot = b""      # the picture of the console waiting to be read, kept in memory only

    def requestStarted(self, job):
        if job.requestUrl().path() == "/__shot.png":
            buf = QBuffer(job)
            buf.setData(QByteArray(self.shot))
            buf.open(QIODevice.OpenModeFlag.ReadOnly)
            job.reply(b"image/png", buf)
            return
        path = (ROOT / (job.requestUrl().path().lstrip("/") or "index.html")).resolve()
        kind = self.TYPES.get(path.suffix)
        if not kind or not path.is_relative_to(ROOT) or not path.is_file():
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        buf = QBuffer(job)
        buf.setData(QByteArray(path.read_bytes()))
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(kind, buf)


class _Offline(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info: QWebEngineUrlRequestInfo):
        if info.requestUrl().scheme() not in ("temple", "blob", "data"):
            info.block(True)


class _Page(QWebEnginePage):
    said = Signal(dict)

    def javaScriptConsoleMessage(self, level, message, line, source):
        if message.startswith(MARK):
            self.said.emit(json.loads(message[len(MARK):]))

    def acceptNavigationRequest(self, url, kind, main_frame):
        return url.scheme() in ("temple", "blob", "data")

    def createWindow(self, kind):
        return None     # its web links do nothing here


class Temple(QObject):
    """look(png bytes) -> answer(dict): the plan for the console in the picture."""
    answer = Signal(dict)

    def __init__(self, store: Path, parent=None):
        super().__init__(parent)
        self.profile = QWebEngineProfile("temple", self)
        self.profile.setPersistentStoragePath(str(store / "temple"))
        self.profile.setCachePath(str(store / "temple-cache"))
        self._files = _Files(self)
        self._offline = _Offline(self)
        self.profile.installUrlSchemeHandler(SCHEME, self._files)
        self.profile.setUrlRequestInterceptor(self._offline)
        self.page = _Page(self.profile, self)
        self.page.setVisible(True)
        for name, code, when in (
            ("bridge", (HERE / "temple_bridge.js").read_text(encoding="utf-8"), QWebEngineScript.InjectionPoint.DocumentCreation),
            ("skin", "document.head.append(Object.assign(document.createElement('style'),{textContent:%s}))"
             % json.dumps((HERE / "temple_skin.css").read_text(encoding="utf-8")), QWebEngineScript.InjectionPoint.DocumentReady),
        ):
            sc = QWebEngineScript()
            sc.setName(name)
            sc.setSourceCode(code)
            sc.setInjectionPoint(when)
            sc.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
            self.page.scripts().insert(sc)
        self.ready = False
        self._queued = None
        self._count = 0
        self.page.said.connect(self._said)
        self.page.load(QUrl("temple://solver/index.html"))

    def _said(self, msg):
        if msg["state"] == "ready":
            self.ready = True
            if self._queued:
                shot, self._queued = self._queued, None
                self.look(shot)
            return
        if msg.pop("id", None) == self._count:    # an answer to an older picture is of no use
            self.answer.emit(msg)

    def look(self, png: bytes):
        if not self.ready:
            self._queued = png
            return
        self._files.shot = png
        self._count += 1
        self.page.runJavaScript(f"poe2Look({self._count})")

    def fresh(self):
        """Drop the plan and start the solver page again; the next look waits for it."""
        self.forget()
        self.ready = False
        self.page.runJavaScript("window.poe2Fresh ? poe2Fresh() : location.reload()")

    def forget(self):
        """Ignore the answer that may still be on its way."""
        self._count += 1
        self._queued = None

    def close(self):
        self.page.deleteLater()
        self.deleteLater()
