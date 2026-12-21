# SPDX-License-Identifier: GPL-3.0-or-later
"""Microsoft's sign-in page in its own small program (mcos-launcher --sign-in-page URL), shown over
the launcher like one of its screens. A browser engine takes a lot of memory and can't be unloaded
once it's in a program, so it lives here and is gone when the sign-in is done."""

import json
import subprocess
import sys

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication, QVBoxLayout, QWidget

from .common import STYLE, button, hbox, label


class SignInPage(QWebEnginePage):
    def __init__(self, profile, prism_command, parent=None):
        super().__init__(profile, parent)
        self.prism_command = prism_command

    def acceptNavigationRequest(self, url, kind, main_frame):
        if url.scheme() == "prismlauncher":
            # Prism registered itself for these links: hand the answer to it
            subprocess.Popen(self.prism_command + [url.toString()], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return False
        return super().acceptNavigationRequest(url, kind, main_frame)


class Window(QWidget):
    def __init__(self, url, prism_command):
        super().__init__()
        self.setWindowTitle("MC OS Launcher: sign in with Microsoft")
        self.setStyleSheet(STYLE)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(60, 30, 60, 30)
        lay.setSpacing(14)
        lay.addWidget(label("Sign in with Microsoft", "title"))
        lay.addWidget(label("Use the Microsoft account you play Minecraft with. This is only needed once.",
                            "subtitle"))
        self.view = QWebEngineView()
        self.profile = QWebEngineProfile(self)  # off the record: nothing kept after the sign-in
        self.view.setPage(SignInPage(self.profile, prism_command, self.view))
        self.view.loadFinished.connect(self.loaded)
        lay.addWidget(self.view, 1)
        self.error = label("", "error")
        self.error.hide()
        lay.addWidget(self.error)
        lay.addWidget(hbox(None, button("Cancel", self.close)))
        self.view.setUrl(QUrl(url))

    def loaded(self, ok):
        host = self.view.url().host()
        if not ok and host not in ("127.0.0.1", "localhost"):
            self.error.setText("Microsoft's page didn't load. Check the internet connection and try again.")
            self.error.show()
        else:
            self.error.hide()


def main(args):
    """args: URL, Prism's command as JSON, and --fullscreen."""
    url, prism_command = args[0], json.loads(args[1])
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication([sys.argv[0]])
    app.setDesktopFileName("mcos-launcher")
    font = app.font()
    font.setPixelSize(17)
    app.setFont(font)
    w = Window(url, prism_command)
    if "--fullscreen" in args:
        w.setGeometry(app.primaryScreen().geometry())
        w.showFullScreen()
    else:
        w.resize(1000, 800)
        w.show()
    return app.exec()
