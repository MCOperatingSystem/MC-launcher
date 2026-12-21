# SPDX-License-Identifier: GPL-3.0-or-later
"""One pack: Play, its mods / resource packs / shaders, adding more, and its settings."""

import os
import subprocess

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QScrollArea,
                             QSlider, QStackedWidget, QVBoxLayout, QWidget)

from .. import content, crash, curseforge, instances, mcos_mods, modrinth, net, updater, versions
from .common import (Row, button, hbox, images, label, letter_picture, message, nice_count, rounded, run_job,
                     search_box)
from .home import pack_picture

KIND_NAMES = {"mods": "Mods", "resourcepack": "Resource packs", "shaderpack": "Shaders", "modpack": "Modpacks"}


def open_folder(path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("MCOS_")}
    subprocess.Popen(["xdg-open", path], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class PackScreen(QWidget):
    play = pyqtSignal(object)
    add_content = pyqtSignal(object, str)
    deleted = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pack = None
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(60, 20, 60, 24)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.setSpacing(24)
        self.pic = QLabel()
        self.pic.setFixedSize(120, 120)
        head.addWidget(self.pic)
        info = QVBoxLayout()
        self.name = label("", "title")
        self.detail = label("", "subtitle")
        info.addStretch()
        info.addWidget(self.name)
        info.addWidget(self.detail)
        info.addStretch()
        head.addLayout(info, 1)
        self.play_button = button("▶  Play", lambda: self.play.emit(self.pack), "play")
        self.delete_button = button("Delete", self.press_delete, "danger")
        self.delete_button.setMinimumHeight(64)
        side = QVBoxLayout()
        side.addWidget(self.play_button)
        side.addWidget(self.delete_button)
        head.addLayout(side)
        lay.addLayout(head)
        self.delete_note = label("", "error")
        self.delete_note.hide()
        lay.addWidget(self.delete_note)

        tabs = QButtonGroup(self)
        self.pages = QStackedWidget()
        self.lists = {}
        row = []
        for i, kind in enumerate(("mods", "resourcepack", "shaderpack")):
            b = button(KIND_NAMES[kind])
            b.setObjectName("tab")
            b.setCheckable(True)
            tabs.addButton(b, i)
            row.append(b)
            self.lists[kind] = ContentList(kind, self)
            self.pages.addWidget(self.lists[kind])
        b = button("Settings")
        b.setObjectName("tab")
        b.setCheckable(True)
        tabs.addButton(b, 3)
        row.append(b)
        self.settings = PackSettings(self)
        self.pages.addWidget(self.settings)
        row[0].setChecked(True)
        tabs.idClicked.connect(self.pages.setCurrentIndex)
        lay.addWidget(hbox(*row, None, spacing=4))
        lay.addWidget(self.pages, 1)
        self.tab_buttons = row

    def show_pack(self, pack):
        self.pack = instances.load(pack.folder) or pack
        p = self.pack
        self.name.setText(p.name)
        played = p.data.get("playSeconds", 0)
        extra = f" · played {played // 3600} h" if played >= 3600 else ""
        held = p.data.get("heldBack") or {}
        if held.get("mods") and versions.version_key(held["minecraft"]) > versions.version_key(p.minecraft):
            extra += (f"\nMinecraft {held['minecraft']} waits for {', '.join(held['mods'])}. "
                      "The pack moves up by itself once it's out.")
        self.detail.setText(p.describe() + extra)
        self.pic.setPixmap(rounded(pack_picture(p), 120, 16))
        for l in self.lists.values():
            l.refresh()
        self.settings.refresh()
        self.reset_delete()
        self.play_button.setFocus()

    def reset_delete(self):
        self.delete_button.setText("Delete")
        self.delete_note.hide()

    def press_delete(self):
        """First press asks, second press deletes."""
        if self.delete_button.text() == "Delete":
            self.delete_button.setText("Yes, delete it")
            self.delete_note.setText(f"Delete “{self.pack.name}”? Its worlds go too (kept in the trash folder "
                                     "for a week). Press “Yes, delete it”, or Play to keep it.")
            self.delete_note.show()
            self.delete_button.setFocus()
            return
        problem = delete_pack(self.pack)
        if problem:
            self.reset_delete()
            self.delete_note.setText(problem)
            self.delete_note.show()
            return
        self.deleted.emit()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        added = []
        for url in e.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith((".jar", ".zip")) and os.path.isfile(path):
                kind = "mods" if path.lower().endswith(".jar") else "resourcepack"
                added += content.add_local_file(self.pack, path, kind)
        if added:
            self.show_pack(self.pack)


class ContentList(QWidget):
    def __init__(self, kind, screen):
        super().__init__()
        self.kind = kind
        self.screen = screen
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(10)
        self.add = button(f"Add {KIND_NAMES[kind].lower()}", lambda: screen.add_content.emit(screen.pack, kind),
                          "primary")
        self.update_button = button("Update all", self.update_all)
        self.folder = button("Open folder", lambda: open_folder(content.folder_for(screen.pack, kind)))
        self.note = label("", "dim")
        extra = []
        if kind == "mods":
            # another modpack's mods and settings, into this pack
            self.merge = button("Merge a modpack in", lambda: screen.add_content.emit(screen.pack, "modpack"))
            extra.append(self.merge)
        lay.addWidget(hbox(self.add, *extra, self.update_button, self.folder, self.note, None))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.body = QWidget()
        self.list = QVBoxLayout(self.body)
        self.list.setSpacing(8)
        scroll.setWidget(self.body)
        lay.addWidget(scroll, 1)

    def refresh(self):
        pack = self.screen.pack
        while self.list.count():
            item = self.list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        items = pack.content(self.kind)
        if self.kind == "mods" and not pack.loader:
            self.add.setEnabled(False)
            self.list.addWidget(label("This pack has no mod loader, so it can't have mods. Make a Fabric pack "
                                      "to use mods.", "dim"))
        else:
            self.add.setEnabled(True)
        if self.kind == "resourcepack":
            self.list.addWidget(label("Every pack has these, and they're turned on by themselves.", "dim"))
        elif self.kind == "shaderpack":
            self.list.addWidget(label("Every pack has these. Packs with Fabric, Quilt or NeoForge get Iris to "
                                      "run them; pick one in Options > Video Settings > Shader Packs.", "dim"))
        if not items and (self.kind != "mods" or pack.loader):
            self.list.addWidget(label(f"No {KIND_NAMES[self.kind].lower()} yet. You can also drop files here.",
                                      "dim"))
        for m in items:
            toggle = button("Turn on" if m["disabled"] else "On", None, None if m["disabled"] else "flat")
            toggle.setToolTip("Turned off: the game doesn't load it" if m["disabled"] else "Click to turn it off")
            toggle.clicked.connect(lambda _=False, it=m: self.toggle(it))
            remove = button("Remove", None, "danger")
            remove.clicked.connect(lambda _=False, it=m, b=remove: self.remove(it, b))
            source = {"modrinth": "Modrinth", "curseforge": "CurseForge", "mcos": "MC OS", "pack": "from the pack",
                      "file": "added by hand"}.get(m.get("source"), "")
            detail = " · ".join(x for x in (m.get("version") or m["file"], source,
                                             "turned off" if m["disabled"] else "") if x)
            row = Row(m["name"], detail, None, [toggle, remove], 40)
            if m["disabled"]:
                row.title.setStyleSheet("font-size: 19px; font-weight: 600; color: #7d838c;")
            self.list.addWidget(row)
        self.list.addStretch()

    def toggle(self, item):
        self.screen.pack.set_disabled(self.kind, item["file"], not item["disabled"])
        self.refresh()

    def remove(self, item, b):
        if b.text() != "Sure?":
            b.setText("Sure?")
            QTimer.singleShot(4000, lambda: b.setText("Remove") if not b.isHidden() else None)
            return
        self.screen.pack.delete_file(self.kind, item["file"])
        self.refresh()

    def update_all(self):
        pack = self.screen.pack
        self.update_button.setEnabled(False)
        self.note.setText("Checking for updates…")

        def work(status):
            u = updater.Updater(lambda line: None)
            plan = u.plan(pack, allow_new_minecraft=False)
            changes = [(i, v) for i, v in plan["updates"] if i["type"] == self.kind]
            for item, v in changes:
                f = modrinth.primary_file(v)
                status(f"Updating {item['name']}…")
                folder = content.folder_for(pack, self.kind)
                new = net.safe_name(f["filename"])
                net.download(f["url"], os.path.join(folder, new + (".disabled" if item["disabled"] else "")),
                             sha1=f["hashes"].get("sha1"), sha512=f["hashes"].get("sha512"))
                if new != item["file"]:
                    for name in (item["file"], item["file"] + ".disabled"):
                        try:
                            os.unlink(os.path.join(folder, name))
                        except OSError:
                            pass
                pack.replace_file(self.kind, item["file"], new, source="modrinth", projectId=v["project_id"],
                                  versionId=v["id"], version=v.get("version_number"), name=item.get("name"))
            if self.kind == "mods":
                for v in plan["additions"]:
                    content.install_modrinth(pack, v["project_id"], "mods", status, version=v)
                content.ensure_keybinds(pack, status)
            return len(changes)

        def done(n):
            self.update_button.setEnabled(True)
            self.note.setText("Everything is up to date." if not n else f"Updated {n}.")
            self.refresh()

        def failed(e):
            self.update_button.setEnabled(True)
            self.note.setText(message(e))

        run_job(work, done, failed, self.note.setText)


class PackSettings(QWidget):
    def __init__(self, screen):
        super().__init__()
        self.screen = screen
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(label("Name", "dim"))
        self.name = QLineEdit()
        self.name.setMaximumWidth(600)
        self.name.editingFinished.connect(self.rename)
        lay.addWidget(self.name)
        lay.addWidget(label("Memory (RAM) for Minecraft", "dim"))
        self.memory = QSlider(Qt.Orientation.Horizontal)
        self.memory.setMaximumWidth(600)
        self.memory_label = label("", None)
        self.memory.valueChanged.connect(self._memory_text)
        self.memory.sliderReleased.connect(self.save_memory)
        self.memory.valueChanged.connect(lambda _: self._memory_timer.start())
        self._memory_timer = QTimer(self)
        self._memory_timer.setSingleShot(True)
        self._memory_timer.setInterval(700)
        self._memory_timer.timeout.connect(self.save_memory)
        lay.addWidget(hbox(self.memory, self.memory_label, None))
        self.auto = QCheckBox("Update mods by themselves (tested before they're put in)")
        self.auto.toggled.connect(lambda v: self.screen.pack.set(autoUpdate=v))
        lay.addWidget(self.auto)
        self.follow = QCheckBox("Move to new Minecraft versions once all its mods are ready")
        self.follow.toggled.connect(lambda v: self.screen.pack.set(followMinecraft=v))
        lay.addWidget(self.follow)
        self.folder = button("Open the pack's folder", lambda: open_folder(self.screen.pack.folder))
        self.delete = button("Delete this pack", self.delete_pack, "danger")
        lay.addWidget(hbox(self.folder, self.delete, None))
        self.note = label("", "dim")
        lay.addWidget(self.note)
        lay.addStretch()

    def refresh(self):
        p = self.screen.pack
        self.name.setText(p.name)
        total = crash.total_memory_mb()
        self.memory.blockSignals(True)
        self.memory.setRange(0, max(2, int(total * 0.75) // 512))
        self.memory.setValue((p.memory or 0) // 512)
        self.memory.blockSignals(False)
        self._memory_text(self.memory.value())
        for box, value in ((self.auto, p.auto_update), (self.follow, p.follows_minecraft)):
            box.blockSignals(True)
            box.setChecked(bool(value))
            box.blockSignals(False)
        self.follow.setVisible(p.loader in (None, "fabric") and p.kind != "modrinth")
        self.note.setText("")

    def _memory_text(self, v):
        self.memory_label.setText("Automatic (Prism decides)" if v == 0 else f"{v * 512 / 1024:g} GB")

    def save_memory(self):
        v = self.memory.value()
        self.screen.pack.set(memory=v * 512 if v else None)

    def rename(self):
        name = self.name.text().strip()
        if name and name != self.screen.pack.name:
            self.screen.pack.set(name=name)
            self.screen.name.setText(name)

    def delete_pack(self):
        self.screen.press_delete()


def delete_pack(pack):
    """Deletes a pack (to the trash folder). Returns what went wrong, in words, or None."""
    from .. import procs
    from ..prism import Prism
    if procs.running_in(pack.folder):
        return "Minecraft is running this pack. Close the game first, then delete it."
    try:
        instances.delete(pack)
    except OSError as e:
        return (f"The pack couldn't be deleted ({e.strerror or e}). Close anything that has its files open "
                "and try again.")
    prism = Prism.find()
    if prism:
        prism.remove_instance(pack.folder)
    return None


def merged_text(name, counts):
    bits = [f"{counts['added']} new"]
    if counts["newer"]:
        bits.append(f"{counts['newer']} swapped for newer versions")
    if counts["kept"]:
        bits.append(f"{counts['kept']} already here")
    return f"Merged {name}: " + ", ".join(bits) + "."


class AddContentScreen(QWidget):
    """Search Modrinth, CurseForge or MC OS's own mods and add them to a pack."""
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pack = None
        self.kind = "mods"
        lay = QVBoxLayout(self)
        lay.setContentsMargins(60, 20, 60, 24)
        lay.setSpacing(12)
        self.title = label("", "title")
        lay.addWidget(self.title)
        self.sources = QButtonGroup(self)
        self.source_buttons = []
        for i, (key, text) in enumerate((("modrinth", "Modrinth"), ("curseforge", "CurseForge"), ("mcos", "MC OS"))):
            b = button(text)
            b.setObjectName("tab")
            b.setCheckable(True)
            b._source = key
            self.sources.addButton(b, i)
            self.source_buttons.append(b)
        self.source_buttons[0].setChecked(True)
        self.sources.idClicked.connect(lambda _: self.search())
        self.box = search_box("Search", lambda _: self.search())
        self.box.setMinimumWidth(500)
        self.from_file = button("From a file…", self.merge_file)
        lay.addWidget(hbox(*self.source_buttons, 20, self.box, self.from_file, None, spacing=4))
        self.note = label("", "dim")
        lay.addWidget(self.note)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.body = QWidget()
        self.list = QVBoxLayout(self.body)
        self.list.setSpacing(8)
        scroll.setWidget(self.body)
        lay.addWidget(scroll, 1)
        self.generation = 0

    def open(self, pack, kind):
        self.pack = pack
        self.kind = kind
        self.title.setText(f"Merge a modpack into {pack.name}" if kind == "modpack"
                           else f"Add {KIND_NAMES[kind].lower()} to {pack.name}")
        # CurseForge can't tell which shaders work with Iris; modpacks come from Modrinth (.mrpack)
        self.source_buttons[1].setVisible(curseforge.available() and kind not in ("shaderpack", "modpack"))
        self.from_file.setVisible(kind == "modpack")
        self.source_buttons[2].setVisible(kind == "mods")
        self.source_buttons[0].setChecked(True)
        self.box.clear()
        self.search()
        self.box.setFocus()

    def source(self):
        return self.sources.checkedButton()._source

    def _clear(self):
        while self.list.count():
            item = self.list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def search(self):
        self.generation += 1
        gen = self.generation
        source, query, pack, kind = self.source(), self.box.text(), self.pack, self.kind
        self._clear()
        self.note.setText(f"Only what works with {pack.describe()} is shown." + (
            " Its mods join this pack's (where both have a mod, the newer one stays) and this pack's own "
            "settings are kept." if kind == "modpack" else ""))
        self.list.addWidget(label("Searching…", "dim"))

        def work(status):
            if source == "modrinth":
                return modrinth.search(query, kind, pack.minecraft, pack.loader, limit=40,
                                       sort="relevance" if query else "downloads")[0]
            if source == "curseforge":
                return curseforge.search(query, kind, pack.minecraft, pack.loader, limit=40)[0]
            return [dict(m, title=m["name"], id=m["repo"], downloads=None, author="MC OS")
                    for m in mcos_mods.mods_for(pack.minecraft, pack.loader, query)]

        def show(hits):
            if gen != self.generation:
                return
            self._clear()
            have = ({m.get("projectId") for m in pack.data.get("merged", [])} if kind == "modpack"
                    else {m.get("projectId") for m in pack.content(kind)})
            if not hits:
                self.list.addWidget(label("Nothing found.", "dim"))
            for h in hits:
                verb = "Merge" if kind == "modpack" else "Add"
                add = button(f"{verb}d ✓" if h["id"] in have else verb, None, None if h["id"] in have else "primary")
                add.setEnabled(h["id"] not in have)
                add.clicked.connect(lambda _=False, hit=h, b=add: self.add(source, hit, b))
                by = f"by {h['author']}" if h.get("author") else ""
                downloads = f"{nice_count(h['downloads'])} downloads" if h.get("downloads") else ""
                detail = h.get("description", "")
                extra = " · ".join(x for x in (by, downloads) if x)
                row = Row(h["title"], detail + ("\n" + extra if extra else ""), letter_picture(h["title"]), [add], 56)
                images().get(h.get("icon"), row.set_picture)
                self.list.addWidget(row)
            self.list.addStretch()

        run_job(work, show, lambda e: gen == self.generation and (self._clear(),
                                                                  self.list.addWidget(label(message(e), "error"))))

    def merge_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a modpack", os.path.expanduser("~"),
                                              "Modrinth modpacks (*.mrpack *.zip)")
        if not path:
            return
        pack = self.pack
        self.from_file.setEnabled(False)

        def done(counts):
            self.from_file.setEnabled(True)
            self.note.setText(merged_text(os.path.basename(path), counts))
            self.changed.emit()

        def failed(e):
            self.from_file.setEnabled(True)
            self.note.setText(message(e))

        run_job(lambda status: content.merge_mrpack_file(pack, path, status), done, failed, self.note.setText)

    def add(self, source, hit, b):
        b.setEnabled(False)
        b.setText("Merging…" if self.kind == "modpack" else "Adding…")
        pack, kind = self.pack, self.kind
        if kind == "modpack":
            def merged(counts):
                b.setText("Merged ✓")
                self.note.setText(merged_text(hit["title"], counts))
                self.changed.emit()

            def not_merged(e):
                b.setEnabled(True)
                b.setText("Merge")
                self.note.setText(message(e))

            run_job(lambda status: content.merge_modrinth_pack(pack, hit["id"], hit["title"], status), merged,
                    not_merged, self.note.setText)
            return

        def work(status):
            if source == "modrinth":
                return content.install_modrinth(pack, hit["id"], kind, status, title=hit["title"])
            if source == "curseforge":
                return content.install_curseforge(pack, hit["id"], kind, status, title=hit["title"], page=hit.get("url"))
            return content.install_mcos(pack, hit, status)

        def done(added):
            b.setText("Added ✓")
            more = [a for a in added[1:]]
            self.note.setText(f"Added {hit['title']}" + (f" and what it needs: {', '.join(more)}." if more else "."))
            self.changed.emit()

        def failed(e):
            b.setEnabled(True)
            b.setText("Add")
            self.note.setText(message(e))
            url = getattr(e, "url", None)
            if url:
                b.setText("Open its page")
                b.clicked.disconnect()
                b.clicked.connect(lambda: open_folder(url))

        run_job(work, done, failed, self.note.setText)
