# SPDX-License-Identifier: GPL-3.0-or-later
"""Signing in to Microsoft, done by Prism Launcher (its sign-in is the one Minecraft accepts),
shown inside the launcher: Prism's window is streamed from the virtual screen, and the Microsoft
page Prism opens comes up in a browser inside this screen."""

import os
import subprocess
import time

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
        self.auto_since = None
        self.auto_pressed = {}
        self.screen = xscreen.shared()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(60, 30, 60, 30)
        lay.setSpacing(14)
        lay.addWidget(label("Sign in with Microsoft", "title"))
        self.help = label("Opening Microsoft's sign-in page…", "subtitle")
        lay.addWidget(self.help)
        self.stack = QStackedWidget()
        self.waiting = label("Opening Microsoft's sign-in page…", "subtitle")
        self.waiting.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.waiting)
        self.stream = StreamView(self.screen)
        self.stack.addWidget(self.stream)
        self.browser = None  # made when Prism first opens a page (it's heavy)
        lay.addWidget(self.stack, 1)
        self.error = label("", "error")
        self.error.hide()
        lay.addWidget(self.error)
        self.back_to_prism = button("Show Prism's window", self.show_stream)
        self.back_to_prism.hide()
        self.own_browser = button("Open it in my browser", self.open_in_browser)
        self.own_browser.hide()
        self.here = button("Sign in inside the launcher instead", self.open_here)
        self.here.hide()
        self.page_url = None
        self.cancel = button("Cancel", lambda: self.stop(False))
        lay.addWidget(hbox(self.own_browser, self.here, self.back_to_prism, None, self.cancel))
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
        self.page_url = None
        self.own_browser.hide()
        self.here.hide()
        self.back_to_prism.hide()
        self.waiting.setText("Opening Microsoft's sign-in page…")
        self.auto_reset()
        if screen is None:
            # no virtual screen: Prism's own window opens, just this once
            self.help.setText("Prism Launcher's sign-in window opened. Sign in there, then come back.")
            self.proc = subprocess.Popen(self.prism.command, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            self.proc = self.prism.start_hidden([], screen, self.url_file)
            self.stream.start()
            # Prism's own sign-in buttons are pressed for the player; its window only shows if that fails
            self.help.setText("This is only needed once.")
            self.stack.setCurrentWidget(self.waiting)
            self.back_to_prism.hide()
            self.timer.start()
            return
        self.show_stream()
        self.timer.start()

    def auto_reset(self):
        self.auto_since = time.monotonic()
        self.auto_pressed = {}

    def auto_signin(self):
        """Presses “Add Microsoft account”, then “Sign in with Microsoft” in Prism's hidden windows
        (both have the keyboard focus when they open), so Microsoft's page opens by itself."""
        if self.auto_since is None or not self.screen.running():
            return
        if time.monotonic() - self.auto_since > 30:
            self.auto_since = None  # didn't work: the player does it in Prism's window
            self.show_stream()
            return
        windows = self.screen.windows()
        if not windows:
            return
        title = windows[-1][4]
        step = "setup" if "Quick Setup" in title else "account" if "Microsoft" in title else None
        if not step:
            return
        now = time.monotonic()
        first_seen = self.auto_pressed.setdefault(step + "-seen", now)
        last = self.auto_pressed.get(step)
        # give the window a moment to be ready, and press again if nothing happened
        if now - first_seen >= 1.5 and (last is None or now - last >= 6):
            self.auto_pressed[step] = now
            self.screen.press("space")

    def env(self):
        return self.prism.environment(self.screen if self.screen.running() else None, self.url_file)

    def show_stream(self):
        self.auto_since = None
        self.own_browser.setVisible(bool(self.page_url))
        if self.stack.currentWidget() is not self.stream:
            self.help.setText("Answer Prism Launcher's question in the window below.")
        self.stack.setCurrentWidget(self.stream)
        self.back_to_prism.hide()
        self.stream.setFocus()

    def open_in_browser(self):
        """The computer's own browser: Microsoft sends it back to Prism on this computer just the same."""
        if not self.page_url:
            return
        subprocess.Popen(["xdg-open", self.page_url], env=dict(os.environ), stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        self.help.setText("This is only needed once.")

    def page_loaded(self, ok):
        if not ok and self.browser is not None and self.browser.url().host() != "127.0.0.1":
            self.error.setText("Microsoft's page didn't load here. Check the internet connection, or open it "
                               "in your browser.")
            self.error.show()
        else:
            self.error.hide()

    def open_page(self, url):
        """Microsoft's page opens in the computer's own browser (the player asked for that); the page
        inside the launcher is the fallback."""
        self.page_url = url
        self.auto_since = None
        self.open_in_browser()
        self.waiting.setText("Sign in on the page that opened in your browser.\n"
                             "This screen carries on by itself when you're done.")
        self.stack.setCurrentWidget(self.waiting)
        self.own_browser.setText("Open the page again")
        self.own_browser.show()
        self.here.setVisible(QWebEngineView is not None)
        self.back_to_prism.show()

    def open_here(self):
        if not self.page_url or QWebEngineView is None:
            return
        if self.browser is None:
            self.browser = QWebEngineView()
            self.browser.loadFinished.connect(self.page_loaded)
            self.stack.addWidget(self.browser)
        profile = QWebEngineProfile(self)  # nothing kept after the sign-in
        page = SignInPage(profile, self.prism, self.env(), self.browser)
        self.browser.setPage(page)
        self.browser.setUrl(QUrl(self.page_url))
        self.help.setText("Sign in with the Microsoft account you play Minecraft with. This is only needed once.")
        self.stack.setCurrentWidget(self.browser)
        self.here.hide()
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
        else:
            self.auto_signin()
        if self.proc and self.proc.poll() is not None and not self.prism.playable_account():
            # Prism closed (Cancel/Finish in its window): start it again
            self.proc = self.prism.start_hidden([], self.screen if self.screen.running() else None, self.url_file)
            if self.stack.currentWidget() is not self.stream:
                self.auto_reset()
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
