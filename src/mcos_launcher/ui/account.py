# SPDX-License-Identifier: GPL-3.0-or-later
"""The Microsoft account Prism plays with: name, skin (change, slim/classic, reset), cape, switch."""

import json
import os

from PyQt6.QtCore import QRect, Qt, pyqtSignal
from PyQt6.QtGui import QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QComboBox, QFileDialog, QLabel, QVBoxLayout, QWidget

from .. import skins
from ..prism import Prism
from .common import PANEL, button, hbox, label, message, run_job


def front_view(png_bytes, slim=False, scale=10):
    """The skin from the front, drawn from its own pixels (no art is made up)."""
    img = QImage.fromData(png_bytes)
    if img.isNull():
        return QPixmap()
    legacy = img.height() == 32
    arm = 3 if slim else 4
    out = QPixmap(16 * scale, 32 * scale)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)

    def part(sx, sy, w, h, dx, dy, mirror=False):
        piece = img.copy(sx, sy, w, h)
        if mirror:
            piece = piece.mirrored(True, False)
        p.drawImage(QRect(dx * scale, dy * scale, w * scale, h * scale), piece)

    # base layer: head, body, right arm (viewer's left), left arm, right leg, left leg
    part(8, 8, 8, 8, 4, 0)
    part(20, 20, 8, 12, 4, 8)
    part(44, 20, arm, 12, 4 - arm, 8)
    if legacy:
        part(44, 20, arm, 12, 12, 8, mirror=True)
        part(4, 20, 4, 12, 4, 20)
        part(4, 20, 4, 12, 8, 20, mirror=True)
    else:
        part(36, 52, arm, 12, 12, 8)
        part(4, 20, 4, 12, 4, 20)
        part(20, 52, 4, 12, 8, 20)
        # second layer (hat, jacket, sleeves, trousers)
        part(40, 8, 8, 8, 4, 0)
        part(20, 36, 8, 12, 4, 8)
        part(44, 36, arm, 12, 4 - arm, 8)
        part(52, 52, arm, 12, 12, 8)
        part(4, 36, 4, 12, 4, 20)
        part(4, 52, 4, 12, 8, 20)
    p.end()
    return out


class AccountScreen(QWidget):
    sign_in = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(60, 24, 60, 30)
        lay.setSpacing(14)
        self.title = label("Your account", "title")
        lay.addWidget(self.title)
        self.sub = label("", "subtitle")
        lay.addWidget(self.sub)
        self.preview = QLabel()
        self.preview.setFixedSize(220, 340)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setStyleSheet(f"background: {PANEL}; border-radius: 16px;")
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setSpacing(12)
        self.change = button("Choose a skin file…", self.choose_skin, "primary")
        self.slim = button("Thin arms", self.toggle_slim)
        self.slim.setCheckable(True)
        self.reset = button("Back to the default skin", self.reset_skin)
        rl.addWidget(hbox(self.change, self.slim, None))
        rl.addWidget(self.reset, 0, Qt.AlignmentFlag.AlignLeft)
        rl.addWidget(label("Cape", "dim"))
        self.capes = QComboBox()
        self.capes.setMinimumWidth(340)
        self.capes.activated.connect(self.pick_cape)
        rl.addWidget(self.capes, 0, Qt.AlignmentFlag.AlignLeft)
        rl.addStretch()
        self.switch = button("Use another Microsoft account", self.switch_account)
        rl.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignLeft)
        self.body = hbox(self.preview, 30, right)
        lay.addWidget(self.body)
        self.signin = button("Sign in with Microsoft", self.switch_account, "primary")
        lay.addWidget(self.signin, 0, Qt.AlignmentFlag.AlignLeft)
        self.note = label("", "dim")
        lay.addWidget(self.note)
        lay.addStretch()
        self.token = None
        self.skin = None

    def refresh(self):
        self.note.setText("")
        prism = Prism.find()
        account = prism.playable_account() if prism else None
        self.setEnabled(True)
        if not account:
            self.sub.setText("Sign in with the Microsoft account that owns Minecraft to play and change your skin.")
            self.body.hide()
            self.signin.show()
            return
        self.body.show()
        self.signin.hide()
        self.sub.setText(f"Playing as {account['name']}")
        self.note.setText("Loading your skin…")

        def work(status):
            acc = account
            if not skins.token_ok(acc):
                status("Refreshing your sign-in…")
                acc = skins.refresh(prism)
            if not skins.token_ok(acc):
                raise skins.SkinError("Your sign-in ran out. Press Play once (it signs in again), then come back.")
            prof = skins.profile(acc["token"])
            active = next((s for s in prof.get("skins", []) if s.get("state") == "ACTIVE"), None)
            data = skins.texture(active["url"]) if active else None
            return acc["token"], prof, active, data

        def done(result):
            self.token, prof, active, data = result
            self.skin = active
            slim = bool(active and active.get("variant") == "SLIM")
            self.slim.setChecked(slim)
            for w in (self.change, self.slim, self.reset, self.capes):
                w.setEnabled(True)
            if data:
                self.preview.setPixmap(front_view(data, slim))
            self.capes.clear()
            self.capes.addItem("No cape", None)
            for c in prof.get("capes", []):
                self.capes.addItem(c.get("alias") or "Cape", c.get("id"))
                if c.get("state") == "ACTIVE":
                    self.capes.setCurrentIndex(self.capes.count() - 1)
            self.note.setText("")

        run_job(work, done, lambda e: self.note.setText(message(e)), self.note.setText)

    def _do(self, fn, text):
        self.note.setText(text)
        run_job(lambda s: fn(), lambda _: self.refresh(), lambda e: self.note.setText(message(e)))

    def choose_skin(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a skin", os.path.expanduser("~"), "Skins (*.png)",
                                              options=QFileDialog.Option.DontUseNativeDialog)
        if path:
            slim = self.slim.isChecked()
            self._do(lambda: skins.upload(self.token, path, slim), "Changing your skin…")

    def toggle_slim(self):
        if self.skin:
            slim = self.slim.isChecked()
            self._do(lambda: skins.set_variant(self.token, self.skin["url"], slim), "Changing the arms…")

    def reset_skin(self):
        self._do(lambda: skins.reset(self.token), "Putting the default skin back…")

    def pick_cape(self, _):
        cape = self.capes.currentData()
        self._do(lambda: skins.set_cape(self.token, cape), "Changing your cape…")

    def switch_account(self):
        prism = Prism.find()
        if prism and prism.accounts() and self.switch.text() != "Press again: you'll sign in again":
            self.switch.setText("Press again: you'll sign in again")
            return
        if prism:
            path = os.path.join(prism.data_dir, "accounts.json")
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                data["accounts"] = []
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=4)
            except (OSError, ValueError):
                pass
        self.sign_in.emit()
