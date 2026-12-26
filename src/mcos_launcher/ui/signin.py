# SPDX-License-Identifier: GPL-3.0-or-later
"""Signing in to Microsoft, done by Prism Launcher (its sign-in is the one Minecraft accepts).
Prism runs on a hidden screen; the launcher presses its buttons, and Microsoft's page opens over the
launcher in a separate small program (mcos-launcher --sign-in-page) that's gone, with all its memory,
once the sign-in is done."""

import json
import os
import subprocess
import sys
import time

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from .. import osdep, paths, procs, winscreen, xscreen
from ..prism import Prism
from .common import button, hbox, label
from .stream import StreamView


def page_command(url, prism_command, fullscreen):
    entry = os.path.realpath(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    if os.path.basename(entry) == "mcos-launcher":
        cmd = [sys.executable, entry]
    else:
        cmd = ["mcos-launcher"]
    cmd += ["--sign-in-page", url, json.dumps(prism_command)]
    return cmd + (["--fullscreen"] if fullscreen else [])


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
        self.screen = xscreen.shared() if osdep.LINUX else winscreen.PrismWindows()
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
        self.page = None  # the sign-in page's own program
        lay.addWidget(self.stack, 1)
        self.error = label("", "error")
        self.error.hide()
        lay.addWidget(self.error)
        self.back_to_prism = button("Show Prism's window", self.show_stream)
        self.back_to_prism.hide()
        self.again = button("Open the sign-in page again", self.open_here, "primary")
        self.again.hide()
        self.own_browser = button("Use my browser instead", self.open_in_browser)
        self.own_browser.hide()
        self.page_url = None
        self.cancel = button("Cancel", lambda: self.stop(False))
        lay.addWidget(hbox(self.again, self.own_browser, self.back_to_prism, None, self.cancel))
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
        self.again.hide()
        self.back_to_prism.hide()
        self.waiting.setText("Opening Microsoft's sign-in page…")
        self.auto_reset()
        if not osdep.LINUX:
            # Microsoft's page opens in the computer's browser, which sends the answer back to Prism
            self.help.setText("This is only needed once.")
            self.waiting.setText(
                "Prism Launcher opens: it signs in for this launcher.\nThen sign in on Microsoft's page in your browser. "
                "This screen carries on by itself when you're done." if osdep.WINDOWS else
                "Prism Launcher opened: it signs in for this launcher.\nPress “Add Microsoft” there, then "
                "“Sign in with Microsoft”, and sign in on the page in your browser.\n"
                "This screen carries on by itself when you're done.")
            self.proc = self.prism.start_hidden([], self.screen)
            self.stack.setCurrentWidget(self.waiting)
            self.timer.start()
            return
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
        if self.auto_since is None or osdep.MAC or not self.screen.running():
            return
        if time.monotonic() - self.auto_since > 30:
            self.auto_since = None  # didn't work: the player does it in Prism's window
            if not osdep.LINUX:
                self.waiting.setText("Sign in with the Prism Launcher window that opened: press “Add Microsoft”, then "
                                     "“Sign in with Microsoft”.\nThis screen carries on by itself when you're done.")
                return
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
        # once per window, after a moment for it to be ready (pressing again would open the page again)
        if now - first_seen >= 1.5 and step not in self.auto_pressed:
            self.auto_pressed[step] = now
            self.screen.press("space")

    def env(self):
        return self.prism.environment(self.screen if self.screen.running() else None, self.url_file)

    def show_stream(self):
        self.auto_since = None
        if not osdep.LINUX:
            return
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
        self.close_page()
        self.waiting.setText("Sign in on the page that opened in your browser.\n"
                             "This screen carries on by itself when you're done.")
        self.again.show()

    def open_page(self, url):
        self.page_url = url
        self.auto_since = None
        self.open_here()

    def open_here(self):
        """Microsoft's page, over the launcher, in its own program."""
        if not self.page_url:
            return
        self.close_page()
        window = self.window()
        self.page = subprocess.Popen(page_command(self.page_url, self.prism.command,
                                                  bool(window and window.isFullScreen())),
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.waiting.setText("Sign in on Microsoft's page.\nThis screen carries on by itself when you're done.")
        self.stack.setCurrentWidget(self.waiting)
        self.again.hide()
        self.own_browser.show()
        self.back_to_prism.show()

    def close_page(self):
        if self.page is not None:
            if self.page.poll() is None:
                procs.stop_tree(self.page.pid)
            self.page = None

    def poll(self):
        if self.prism.playable_account():
            self.stop(True)
            return
        try:
            with open(self.url_file, encoding="utf-8") as f:
                urls = [u.strip() for u in f if u.strip()]
        except OSError:
            urls = []
        if self.page is not None and self.page.poll() is not None:
            # the page was closed before the sign-in finished
            self.page = None
            self.waiting.setText("The sign-in page was closed.")
            self.again.show()
            self.again.setFocus()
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
        self.close_page()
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
