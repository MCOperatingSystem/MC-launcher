# SPDX-License-Identifier: GPL-3.0-or-later
"""Making a pack: MC OS packs, Modrinth modpacks, or a custom pack (version + mod loader)."""

import os
import re

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLineEdit, QProgressBar, QScrollArea,
                             QVBoxLayout, QWidget)

from .. import content, instances, modrinth, versions
from .common import (Row, Tile, button, default_pack_picture, hbox, images, label, letter_picture, message, nice_count,
                     run_job, search_box)


class Screen(QWidget):
    """A screen with a title, a line under it and a body."""

    def __init__(self, title, subtitle=""):
        super().__init__()
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(60, 24, 60, 30)
        self.outer.setSpacing(14)
        self.title = label(title, "title")
        self.outer.addWidget(self.title)
        self.subtitle = label(subtitle, "subtitle")
        self.outer.addWidget(self.subtitle)
        self.subtitle.setVisible(bool(subtitle))


class Busy(QWidget):
    """Doing something that takes a while: what, and how far along."""

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(60, 60, 60, 60)
        lay.addStretch()
        self.title = label("", "title")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status = label("", "subtitle")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedSize(640, 14)
        lay.addWidget(self.title)
        lay.addSpacing(18)
        lay.addWidget(self.bar, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(10)
        lay.addWidget(self.status)
        lay.addStretch()

    def show_work(self, title, status="Working…"):
        self.title.setText(title)
        self.set_status(status)

    def set_status(self, text):
        """"Downloading mods (3/40)…" fills the bar to 3/40 and shows "Downloading mods…"."""
        m = re.search(r"\s*\((\d+)/(\d+)\)", text)
        if m and int(m.group(2)):
            self.bar.setRange(0, int(m.group(2)))
            self.bar.setValue(int(m.group(1)))
            text = text[:m.start()] + text[m.end():]
        else:
            self.bar.setRange(0, 0)  # moving bar: how long isn't known
        self.status.setText(text)


class NewPackScreen(Screen):
    chosen = pyqtSignal(str)

    def __init__(self):
        super().__init__("New pack", "Where should it come from?")
        row = QHBoxLayout()
        row.setSpacing(22)
        self.tiles = []
        for kind, title, sub in (
                ("mcos", "MC OS packs", "Packs made by MC OS for PvP, building, technical and survival. "
                                        "They update themselves to new Minecraft versions."),
                ("modrinth", "Modrinth modpacks", "Search thousands of modpacks on Modrinth and pick one."),
                ("custom", "Custom pack", "Pick the Minecraft version and mod loader, then add the mods you "
                                          "want yourself.")):
            t = Tile(title, sub, None, size=(380, 220))
            t.clicked.connect(lambda _=False, k=kind: self.chosen.emit(k))
            row.addWidget(t)
            self.tiles.append(t)
        row.addStretch()
        self.outer.addLayout(row)
        self.outer.addStretch()

    def showEvent(self, e):
        super().showEvent(e)
        self.tiles[0].setFocus()


class McosPacksScreen(Screen):
    install = pyqtSignal(object, object, object)  # entry, defaults, minecraft (None: newest)

    def __init__(self):
        super().__init__("MC OS packs", "Made by MC OS. Every pack has our favourite performance and "
                                        "quality-of-life mods, plus the mods for what it's made for.")
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.body = QWidget()
        self.list = QVBoxLayout(self.body)
        self.list.setSpacing(10)
        scroll.setWidget(self.body)
        self.outer.addWidget(scroll, 1)
        self.data = None

    def refresh(self):
        self._clear()
        self.list.addWidget(label("Loading…", "dim"))
        run_job(lambda status: content.mcos_pack_list(), self.show_packs,
                lambda e: (self._clear(), self.list.addWidget(label(message(e), "error"))))

    def _clear(self):
        while self.list.count():
            item = self.list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def show_packs(self, data):
        self._clear()
        self.data = data
        defaults = data.get("defaults", [])
        cats = {c["id"]: c for c in data.get("categories", [])}
        packs = sorted(data.get("packs", []), key=lambda p: (list(cats).index(p.get("category"))
                                                             if p.get("category") in cats else 99,
                                                             p.get("priority", 1)))
        first = None
        for entry in packs:
            mods = [m.get("name", m["id"]) for m in entry.get("mods", [])]
            detail = entry.get("description", "")
            if mods:
                detail += f"\nIncludes {', '.join(mods)} and {len(defaults)} everyday mods."
            versions_box = QComboBox()
            versions_box.addItem("Newest Minecraft that works", None)
            versions_box.setMinimumWidth(300)
            get = button("Get", None, "primary")
            get.clicked.connect(lambda _=False, e=entry, v=versions_box: self.install.emit(e, defaults, v.currentData()))
            more = button("Other versions…")
            more.clicked.connect(lambda _=False, e=entry, v=versions_box, m=None: self._load_versions(e, defaults, v))
            row = Row(entry.get("name", entry.get("id")), detail, default_pack_picture(), [more, versions_box, get], 72)
            versions_box.hide()
            more._box = versions_box
            self.list.addWidget(row)
            first = first or get
        self.list.addStretch()
        if first:
            first.setFocus()

    def _load_versions(self, entry, defaults, box):
        sender = self.sender()
        if sender:
            sender.setEnabled(False)
            sender.setText("Checking…")

        def done(found):
            if sender:
                sender.hide()
            box.show()
            for v in found:
                box.addItem(f"Minecraft {v}", v)
            box.setFocus()

        run_job(lambda status: content.mcos_pack_versions(entry, defaults), done,
                lambda e: sender and sender.setText("Couldn't check"))


class ModrinthPacksScreen(Screen):
    install = pyqtSignal(object, object)  # project hit, minecraft or None
    import_file = pyqtSignal(str)  # a .mrpack on the computer

    def __init__(self):
        super().__init__("Modrinth modpacks")
        self.search = search_box("Search Modrinth modpacks", lambda _: self.refresh())
        self.version = QComboBox()
        self.version.addItem("Any Minecraft version", None)
        self.version.currentIndexChanged.connect(lambda _: self.refresh())
        self.outer.addWidget(hbox(self.search, self.version, button("Import a file…", self._pick_file), None))
        self.search.setMinimumWidth(500)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.body = QWidget()
        self.list = QVBoxLayout(self.body)
        self.list.setSpacing(10)
        scroll.setWidget(self.body)
        self.outer.addWidget(scroll, 1)
        self.job = None
        self.loaded_versions = False

    def _pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a modpack", os.path.expanduser("~"),
                                              "Modrinth modpacks (*.mrpack *.zip)")
        if path:
            self.import_file.emit(path)

    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded_versions:
            self.loaded_versions = True
            run_job(lambda s: versions.releases(), self._fill_versions)
        self.search.setFocus()

    def _fill_versions(self, vs):
        self.version.blockSignals(True)
        for v in vs:
            self.version.addItem(f"Minecraft {v}", v)
        self.version.blockSignals(False)

    def refresh(self):
        query = self.search.text()
        mc = self.version.currentData()
        self._clear()
        self.list.addWidget(label("Searching…", "dim"))
        self.job = run_job(lambda s: modrinth.search(query, "modpack", mc, limit=40, sort="relevance"),
                           self.show_hits, lambda e: (self._clear(), self.list.addWidget(label(message(e), "error"))))

    def _clear(self):
        while self.list.count():
            item = self.list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def show_hits(self, result):
        hits, total = result
        self._clear()
        if not hits:
            self.list.addWidget(label("No modpacks found.", "dim"))
        for h in hits:
            get = button("Get", None, "primary")
            get.clicked.connect(lambda _=False, hit=h: self.install.emit(hit, self.version.currentData()))
            row = Row(h["title"], f"{h['description']}\nby {h['author']} · {nice_count(h['downloads'])} downloads",
                      letter_picture(h.get("title")), [get], 64)
            images().get(h["icon"], row.set_picture)
            self.list.addWidget(row)
        self.list.addStretch()


class CustomPackScreen(Screen):
    create = pyqtSignal(str, str, object, object)  # name, minecraft, loader, loader version (None: newest)

    def __init__(self):
        super().__init__("Custom pack", "Pick a Minecraft version and a mod loader. You add mods afterwards.")
        form = QVBoxLayout()
        form.setSpacing(12)
        form.addWidget(label("Name", "dim"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("My pack")
        self.name.setMaximumWidth(600)
        form.addWidget(self.name)
        form.addWidget(label("Minecraft version", "dim"))
        self.version = QComboBox()
        self.version.setMinimumWidth(320)
        self.version.setMaximumWidth(600)
        self.snapshots = QCheckBox("Show snapshots (test versions)")
        self.snapshots.toggled.connect(lambda _: self.load_versions())
        form.addWidget(hbox(self.version, self.snapshots, None))
        form.addWidget(label("Mod loader", "dim"))
        self.loaders = QButtonGroup(self)
        row = []
        for i, (key, text) in enumerate(((None, "None (vanilla)"), ("fabric", "Fabric"), ("quilt", "Quilt"),
                                         ("forge", "Forge"), ("neoforge", "NeoForge"))):
            b = button(text)
            b.setCheckable(True)
            b.setObjectName("tab")
            b._loader = key
            self.loaders.addButton(b, i)
            row.append(b)
        row[1].setChecked(True)
        self.loaders.buttonToggled.connect(lambda *_: self.load_loader_versions())
        form.addWidget(hbox(*row, None))
        self.loader_note = label("", "dim")
        form.addWidget(self.loader_note)
        self.loader_version = QComboBox()
        self.loader_version.setMinimumWidth(240)
        self.loader_version.setMaximumWidth(600)
        self.advanced = QCheckBox("Choose the loader version myself")
        self.advanced.toggled.connect(self.loader_version.setVisible)
        self.loader_version.hide()
        form.addWidget(hbox(self.advanced, self.loader_version, None))
        self.outer.addLayout(form)
        self.error = label("", "error")
        self.outer.addWidget(self.error)
        self.go = button("Make the pack", self._create, "primary")
        self.outer.addWidget(hbox(self.go, None))
        self.outer.addStretch()
        self.version.currentIndexChanged.connect(lambda _: self.load_loader_versions())
        self.loaded = False

    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded:
            self.loaded = True
            self.load_versions()
        self.version.setFocus()

    def loader(self):
        b = self.loaders.checkedButton()
        return b._loader if b else None

    def load_versions(self):
        snaps = self.snapshots.isChecked()
        self.version.clear()
        self.version.addItem("Loading…", None)

        def fill(vs):
            self.version.blockSignals(True)
            self.version.clear()
            for v in vs:
                self.version.addItem(v["id"] + ("" if v["type"] == "release" else "  (snapshot)"), v["id"])
            self.version.blockSignals(False)
            self.load_loader_versions()

        run_job(lambda s: versions.minecraft(snaps), fill, lambda e: self.error.setText(message(e)))

    def load_loader_versions(self):
        mc = self.version.currentData()
        loader = self.loader()
        self.loader_version.clear()
        self.loader_note.setText("")
        self.go.setEnabled(bool(mc))
        if not mc or not loader:
            self.advanced.setVisible(False)
            return
        self.advanced.setVisible(True)
        self.loader_note.setText("Checking…")

        def fill(vs):
            if mc != self.version.currentData() or loader != self.loader():
                return
            self.loader_version.clear()
            for v in vs:
                self.loader_version.addItem(v["version"] + ("" if v["stable"] else "  (beta)"), v["version"])
            if not vs:
                self.loader_note.setText(f"{instances.LOADER_NAMES[loader]} isn't out for Minecraft {mc}.")
                self.go.setEnabled(False)
            else:
                self.loader_note.setText("")
                self.go.setEnabled(True)

        run_job(lambda s: versions.loader_versions(loader, mc), fill,
                lambda e: self.loader_note.setText(message(e)))

    def _create(self):
        mc = self.version.currentData()
        if not mc:
            return
        loader = self.loader()
        name = self.name.text().strip() or (f"{instances.LOADER_NAMES[loader]} {mc}" if loader else f"Minecraft {mc}")
        lv = self.loader_version.currentData() if self.advanced.isChecked() and loader else None
        self.create.emit(name, mc, loader, lv)
