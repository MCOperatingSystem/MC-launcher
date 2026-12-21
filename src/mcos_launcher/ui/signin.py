# SPDX-License-Identifier: GPL-3.0-or-later
"""Signing in to Microsoft, done by Prism Launcher (its sign-in is the one Minecraft accepts),
shown inside the launcher: Prism's window is streamed from the virtual screen, and the Microsoft
page Prism opens comes up in a browser inside this screen."""

import os
import subprocess

from PyQt6.QtCore import Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from .. import paths, procs, xscreen
from ..prism import Prism
from .common import button, hbox, label
from .stream import StreamView

try:
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
    from PyQt6.QtWebEngineWidgets import QWebEngineView
except ImportError:  # no QtWebEngine: the page opens in the computer's browser instead
    QWebEngineView = None


if QWebEngineView is not None:
    class SignInPage(QWebEnginePage):
        def __init__(self, profile, prism, env, parent=None):
            super().__init__(profile, parent)
            self.prism = prism
            self.env = env

        def acceptNavigationRequest(self, url, kind, main_frame):
            if url.scheme() == "prismlauncher":
                # Prism registered itself for these links: hand the answer to it
                subprocess.Popen(self.prism.command + [url.toString()], env=self.env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return False
            return super().acceptNavigationRequest(url, kind, main_frame)


class SignInScreen(QWidget):
    """finished(True) once Prism has a Microsoft account that owns Minecraft."""
    finished = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.prism = None
        self.proc = None
        self.url_file = None
        self.urls_seen = 0
        self.screen = xscreen.shared()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(60, 30, 60, 30)
        lay.setSpacing(14)
        lay.addWidget(label("Sign in with Microsoft", "title"))
        self.help = label("In the window below, click “Add Microsoft account”, then “Sign in with "
                          "Microsoft”. You can also open microsoft.com/link on your phone and type the "
                          "code it shows. This is only needed once.", "subtitle")
        lay.addWidget(self.help)
        self.stack = QStackedWidget()
        self.stream = StreamView(self.screen)
        self.stack.addWidget(self.stream)
        self.browser = None  # made when Prism first opens a page (it's heavy)
        lay.addWidget(self.stack, 1)
        self.error = label("", "error")
        self.error.hide()
        lay.addWidget(self.error)
        self.back_to_prism = button("Show Prism's window", self.show_stream)
        self.back_to_prism.hide()
        self.cancel = button("Cancel", lambda: self.stop(False))
        lay.addWidget(hbox(self.back_to_prism, None, self.cancel))
        self.timer = QTimer(self)
        self.timer.setInterval(800)
        self.timer.timeout.connect(self.poll)

    def start(self):
        self.error.hide()
        self.prism = Prism.find()
        if not self.prism:
            self.fail("Prism Launcher isn't installed, so Minecraft can't be started. Reinstall the MC OS Launcher.")
            return
        self.prism.prepare()
        self.prism.stop_hidden()
        screen = None
        if xscreen.VirtualScreen.available():
            try:
                self.screen.start()
                screen = self.screen
            except OSError:
                screen = None
        self.url_file = os.path.join(paths.runtime(), "signin-urls")
        open(self.url_file, "w").close()
        self.urls_seen = 0
        if screen is None:
            # no virtual screen: Prism's own window opens, just this once
            self.help.setText("Prism Launcher's sign-in window opened. Sign in there, then come back.")
            self.proc = subprocess.Popen(self.prism.command, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            self.proc = self.prism.start_hidden([], screen, self.url_file)
            self.stream.start()
            self.stream.setFocus()
        self.show_stream()
        self.timer.start()

    def env(self):
        return self.prism.environment(self.screen if self.screen.running() else None, self.url_file)

    def show_stream(self):
        if self.stack.currentWidget() is not self.stream:
            self.help.setText("Answer Prism Launcher's question in the window below.")
        self.stack.setCurrentWidget(self.stream)
        self.back_to_prism.hide()
        self.stream.setFocus()

    def open_page(self, url):
        if self.browser is None and QWebEngineView is not None:
            self.browser = QWebEngineView()
            self.stack.addWidget(self.browser)
        if self.browser is None:
            real = dict(os.environ)
            subprocess.Popen(["xdg-open", url], env=real, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.help.setText("The Microsoft sign-in opened in your browser. Sign in there, then come back.")
            return
        profile = QWebEngineProfile(self)  # nothing kept after the sign-in
        page = SignInPage(profile, self.prism, self.env(), self.browser)
        self.browser.setPage(page)
        self.browser.setUrl(QUrl(url))
        self.help.setText("Sign in on Microsoft's page below. When it says you can close it, you're done.")
        self.stack.setCurrentWidget(self.browser)
        self.back_to_prism.show()
        self.browser.setFocus()

    def poll(self):
        if self.prism.playable_account():
            self.stop(True)
            return
        try:
            with open(self.url_file, encoding="utf-8") as f:
                urls = [u.strip() for u in f if u.strip()]
        except OSError:
            urls = []
        if len(urls) > self.urls_seen:
            self.urls_seen = len(urls)
            if urls[-1].startswith(("https://", "http://")):
                self.open_page(urls[-1])
        if self.proc and self.proc.poll() is not None and not self.prism.playable_account():
            # Prism closed (Cancel/Finish in its window): start it again
            self.proc = self.prism.start_hidden([], self.screen if self.screen.running() else None, self.url_file)
        accounts = self.prism.accounts()
        if accounts and not any(a["owns"] for a in accounts):
            self.error.setText("That Microsoft account doesn't own Minecraft: Java Edition. Sign in with the "
                               "account you bought it with.")
            self.error.show()

    def stop(self, ok):
        self.timer.stop()
        self.stream.stop()
        if self.browser is not None:
            self.browser.setUrl(QUrl("about:blank"))
        if self.proc:
            procs.stop_tree(self.proc.pid)
            self.proc = None
        if self.prism:
            self.prism.stop_hidden()
        self.finished.emit(ok)

    def fail(self, text):
        self.error.setText(text)
        self.error.show()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.stack.currentWidget() is not self.stream:
            self.show_stream()
            return
        super().keyPressEvent(e)
