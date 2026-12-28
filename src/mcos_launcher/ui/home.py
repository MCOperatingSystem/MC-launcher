# SPDX-License-Identifier: GPL-3.0-or-later
"""The first screen: Play the pack played last, and every pack below it."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QFrame, QMenu, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from .. import instances
from .common import PANEL, Tile, button, default_pack_picture, label, rounded
from .grid import TileGrid


def pack_picture(pack):
    path = pack.icon_path()
    pix = QPixmap(path) if path else QPixmap()
    return pix if not pix.isNull() else default_pack_picture()


class HomeScreen(QWidget):
    open_pack = pyqtSignal(object)
    play_pack = pyqtSignal(object)
    delete_pack = pyqtSignal(object)
    new_pack = pyqtSignal(str)  # "", "mcos", "modrinth" or "custom"

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(60, 24, 60, 40)
        self.lay.setSpacing(22)

        # the pack played last
        self.hero = QFrame()
        self.hero.setStyleSheet(f"QFrame {{ background: {PANEL}; border-radius: 20px; }}")
        h = QHBoxLayout(self.hero)
        h.setContentsMargins(28, 28, 28, 28)
        h.setSpacing(30)
        self.hero_pic = QLabel()
        self.hero_pic.setFixedSize(200, 200)
        h.addWidget(self.hero_pic)
        info = QVBoxLayout()
        info.setSpacing(8)
        self.hero_kicker = label("Play again", "dim")
        self.hero_name = label("", "title")
        self.hero_detail = label("", "subtitle")
        info.addWidget(self.hero_kicker)
        info.addWidget(self.hero_name)
        info.addWidget(self.hero_detail)
        info.addStretch()
        self.play_button = button("▶  Play", self._play_hero, "play")
        self.hero_open = button("Mods and settings", self._open_hero)
        row = QHBoxLayout()
        row.addWidget(self.play_button)
        row.addSpacing(10)
        row.addWidget(self.hero_open)
        row.addStretch()
        info.addLayout(row)
        h.addLayout(info, 1)
        self.lay.addWidget(self.hero)

        # nothing yet
        self.welcome = QWidget()
        wl = QVBoxLayout(self.welcome)
        wl.setContentsMargins(0, 30, 0, 0)
        wl.addWidget(label("Welcome! Make your first pack.", "title"))
        wl.addWidget(label("A pack is your own copy of Minecraft with the mods you like. Pick one of ours, "
                           "one from Modrinth, or choose a version yourself.", "subtitle"))
        starts = QHBoxLayout()
        starts.setSpacing(18)
        for kind, title, sub in (("mcos", "MC OS packs", "Ready-made packs for PvP, building and more"),
                                 ("modrinth", "Modrinth modpacks", "Thousands of modpacks from Modrinth"),
                                 ("custom", "Custom pack", "Pick a Minecraft version and mod loader")):
            t = Tile(title, sub, None, size=(330, 150), wide=False)
            t.clicked.connect(lambda _=False, k=kind: self.new_pack.emit(k))
            starts.addWidget(t)
        starts.addStretch()
        wl.addLayout(starts)
        self.lay.addWidget(self.welcome)

        self.packs_title = label("Your packs", "title")
        self.packs_title.setStyleSheet("font-size: 26px; font-weight: 700;")
        self.lay.addWidget(self.packs_title)
        self.grid = TileGrid(240)
        self.lay.addWidget(self.grid)
        self.lay.addStretch()
        self.hero_pack = None

    def refresh(self):
        packs = instances.all_packs()
        self.hero_pack = packs[0] if packs else None
        self.hero.setVisible(bool(packs))
        self.welcome.setVisible(not packs)
        self.packs_title.setVisible(bool(packs))
        if self.hero_pack:
            p = self.hero_pack
            self.hero_kicker.setText("Play again" if p.data.get("lastPlayed") else
                                     "Not finished" if p.data.get("unfinished") else "Ready to play")
            self.hero_name.setText(p.name)
            self.hero_detail.setText(p.describe())
            self.hero_pic.setPixmap(rounded(pack_picture(p), 200, 18))
        tiles = []
        new = Tile("New pack", "MC OS, Modrinth or your own", None, size=(240, 280))
        new.set_picture(_plus_picture())
        new.clicked.connect(lambda: self.new_pack.emit(""))
        tiles.append(new)
        for p in packs:
            t = Tile(p.name, p.describe(), pack_picture(p), size=(240, 280))
            t.clicked.connect(lambda _=False, pk=p: self.open_pack.emit(pk))
            t.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            t.customContextMenuRequested.connect(lambda pos, pk=p, tile=t: self._menu(pk, tile, pos))
            tiles.append(t)
        self.grid.set_tiles(tiles)
        if packs:
            self.play_button.setFocus()
        else:
            self.welcome.findChild(Tile).setFocus()

    def _menu(self, pack, tile, pos):
        """Right-click on a pack: play, open, delete."""
        menu = QMenu(self)
        menu.addAction("▶  Play", lambda: self.play_pack.emit(pack))
        menu.addAction("Mods and settings", lambda: self.open_pack.emit(pack))
        menu.addSeparator()
        menu.addAction("Delete this pack…", lambda: self.delete_pack.emit(pack))
        menu.exec(tile.mapToGlobal(pos))

    def _play_hero(self):
        if self.hero_pack:
            self.play_pack.emit(self.hero_pack)

    def _open_hero(self):
        if self.hero_pack:
            self.open_pack.emit(self.hero_pack)


def _plus_picture():
    from PyQt6.QtGui import QColor, QFont, QPainter
    pix = QPixmap(200, 200)
    pix.fill(QColor("#262a31"))
    p = QPainter(pix)
    p.setPen(QColor("#6cc04a"))
    f = QFont()
    f.setPixelSize(120)
    f.setBold(True)
    p.setFont(f)
    p.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "+")
    p.end()
    return pix
