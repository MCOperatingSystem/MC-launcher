# SPDX-License-Identifier: GPL-3.0-or-later
"""The player's packs. Each is a folder in instances/ (the game folder: mods, saves, options.txt)
with mcos-pack.json describing it."""

import datetime
import os
import re
import shutil
import time

from . import net, paths, procs

FILE = "mcos-pack.json"
LOADER_NAMES = {None: "Vanilla", "fabric": "Fabric", "quilt": "Quilt", "forge": "Forge", "neoforge": "NeoForge"}
CONTENT_FOLDERS = {"mods": "mods", "resourcepack": "resourcepacks", "shaderpack": "shaderpacks"}
SHARED_KINDS = ("resourcepack", "shaderpack")  # one folder for every pack


def shared_folder(kind):
    return os.path.join(paths.root(), "shared", CONTENT_FOLDERS[kind])


def _shared_meta_path():
    return os.path.join(paths.root(), "shared", "content.json")


def shared_meta():
    data = net.read_json(_shared_meta_path(), [])
    return data if isinstance(data, list) else []


def save_shared_meta(entries):
    os.makedirs(os.path.dirname(_shared_meta_path()), exist_ok=True)
    net.write_json(_shared_meta_path(), entries)


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


class Pack:
    def __init__(self, folder, data):
        self.folder = folder
        self.data = data

    # ---- what it is ----

    name = property(lambda s: s.data.get("name") or os.path.basename(s.folder))
    minecraft = property(lambda s: s.data.get("minecraft"))
    loader = property(lambda s: s.data.get("loader"))
    loader_version = property(lambda s: s.data.get("loaderVersion"))
    kind = property(lambda s: s.data.get("kind", "custom"))
    memory = property(lambda s: s.data.get("memory"))
    java = property(lambda s: s.data.get("java"))
    icon = property(lambda s: s.data.get("icon"))

    @property
    def id(self):
        return os.path.basename(self.folder)

    @property
    def auto_update(self):
        value = self.data.get("autoUpdate")
        return value if value is not None else self.loader == "fabric"

    @property
    def follows_minecraft(self):
        """The updater may move it to a newer Minecraft (packs made here, not downloaded ones)."""
        return bool(self.data.get("followMinecraft"))

    def describe(self):
        loader = LOADER_NAMES.get(self.loader, self.loader or "")
        return (f"Minecraft {self.minecraft}" + ("" if not self.loader else f" · {loader}")
                + (" · didn't finish downloading" if self.data.get("unfinished") else ""))

    def icon_path(self):
        icon = os.path.join(self.folder, "mcos-icon.png")
        return icon if os.path.isfile(icon) else None

    # ---- saving ----

    def save(self):
        net.write_json(os.path.join(self.folder, FILE), self.data)

    def set(self, **values):
        for k, v in values.items():
            if v is None:
                self.data.pop(k, None)
            else:
                self.data[k] = v
        self.save()

    def played(self, seconds):
        self.data["lastPlayed"] = now()
        self.data["playSeconds"] = int(self.data.get("playSeconds", 0)) + int(seconds)
        self.save()

    def spec(self):
        """What Prism needs to run it."""
        return {"name": self.name, "minecraft": self.minecraft, "loader": self.loader,
                "loader_version": self.loader_version, "memory": self.memory, "java": self.java,
                "game_dir": self.folder}

    # ---- mods, resource packs, shaders ----

    def content_folder(self, kind):
        if kind in SHARED_KINDS:
            self.share(kind)
        return os.path.join(self.folder, CONTENT_FOLDERS[kind])

    def share(self, kind):
        """The pack's resource packs / shaders folder becomes the one every pack uses."""
        from . import shared
        shared.link_folder(self.folder, CONTENT_FOLDERS[kind], shared_folder(kind))
        mine = [m for m in self.data.get("content", []) if m.get("type", "mods") == kind]
        if mine:
            entries = shared_meta()
            have = {(m.get("type"), m.get("file")) for m in entries}
            entries += [m for m in mine if (m.get("type"), m.get("file")) not in have]
            save_shared_meta(entries)
            self.data["content"] = [m for m in self.data.get("content", []) if m.get("type", "mods") != kind]
            self.save()

    def _entries(self, kind):
        return shared_meta() if kind in SHARED_KINDS else self.data.get("content", [])

    def _set_entries(self, kind, keep, add=None):
        """Keeps the entries of `kind` for which keep(entry) is true, then adds `add`."""
        if kind in SHARED_KINDS:
            entries = [m for m in shared_meta() if keep(m)] + ([add] if add else [])
            save_shared_meta(entries)
            return
        content = [m for m in self.data.get("content", []) if keep(m)] + ([add] if add else [])
        self.data["content"] = content
        self.save()

    def content(self, kind="mods"):
        """Files of a kind: [{file, path, disabled, name, ...metadata}] sorted by name."""
        folder = self.content_folder(kind)
        meta = {m.get("file"): m for m in self._entries(kind) if m.get("type", "mods") == kind}
        out = []
        try:
            names = os.listdir(folder)
        except OSError:
            names = []
        for name in names:
            path = os.path.join(folder, name)
            if not os.path.isfile(path):
                continue
            disabled = name.endswith(".disabled")
            base = name[:-len(".disabled")] if disabled else name
            ext = base.rsplit(".", 1)[-1].lower() if "." in base else ""
            if kind == "mods" and ext != "jar":
                continue
            if kind != "mods" and ext != "zip":
                continue
            m = dict(meta.get(base, {}))
            m.update({"file": base, "path": path, "disabled": disabled, "type": kind})
            m.setdefault("name", pretty_name(base))
            out.append(m)
        out.sort(key=lambda m: m["name"].lower())
        return out

    def remember(self, kind, file, **info):
        """Saves where a file came from (Modrinth project, version...) so it can be updated."""
        entry = {"type": kind, "file": file}
        entry.update({k: v for k, v in info.items() if v is not None})
        self._set_entries(kind, lambda m: not (m.get("file") == file and m.get("type", "mods") == kind), entry)

    def forget(self, kind, file):
        self._set_entries(kind, lambda m: not (m.get("file") == file and m.get("type", "mods") == kind))

    def replace_file(self, kind, old_file, new_file, **info):
        meta = next((m for m in self._entries(kind)
                     if m.get("file") == old_file and m.get("type", "mods") == kind), {})
        self.forget(kind, old_file)
        merged = {k: v for k, v in meta.items() if k not in ("type", "file")}
        merged.update(info)
        self.remember(kind, new_file, **merged)

    def set_disabled(self, kind, file, disabled):
        folder = self.content_folder(kind)
        on, off = os.path.join(folder, file), os.path.join(folder, file + ".disabled")
        if disabled and os.path.exists(on):
            os.replace(on, off)
        elif not disabled and os.path.exists(off):
            os.replace(off, on)

    def delete_file(self, kind, file):
        folder = self.content_folder(kind)
        for name in (file, file + ".disabled"):
            try:
                os.unlink(os.path.join(folder, name))
            except OSError:
                pass
        self.forget(kind, file)

    def project_ids(self, kind="mods"):
        return {m.get("projectId") for m in self.content(kind) if m.get("projectId")}

    def worlds(self):
        saves = os.path.join(self.folder, "saves")
        out = []
        try:
            for name in os.listdir(saves):
                level = os.path.join(saves, name, "level.dat")
                if os.path.isfile(level):
                    out.append((name, os.path.getmtime(level)))
        except OSError:
            pass
        return sorted(out, key=lambda w: -w[1])


def pretty_name(file):
    name = re.sub(r"\.(jar|zip)$", "", file, flags=re.I)
    name = re.split(r"[-_+](?=v?\d)", name, maxsplit=1)[0]
    return name.replace("_", " ").replace("-", " ").strip() or file


def load(folder):
    data = net.read_json(os.path.join(folder, FILE))
    if not isinstance(data, dict) or not data.get("minecraft"):
        return None
    return Pack(folder, data)


def all_packs():
    """Every pack that is ready (not the ones still being made)."""
    return [p for p in _every_pack() if not p.data.get("making")]


def _every_pack():
    root = paths.instances()
    packs = []
    try:
        names = os.listdir(root)
    except OSError:
        return []
    for name in names:
        folder = os.path.join(root, name)
        if os.path.isdir(folder) and not name.startswith("."):
            pack = load(folder)
            if pack:
                packs.append(pack)
    # most recently played (or made) first
    packs.sort(key=lambda p: p.data.get("lastPlayed") or p.data.get("created") or "", reverse=True)
    return packs


def unique_folder(name):
    root = paths.instances()
    os.makedirs(root, exist_ok=True)
    base = re.sub(r"[^A-Za-z0-9._ -]", "", name).strip().replace(" ", "-") or "pack"
    base = base[:60]
    candidate = base
    n = 2
    while os.path.exists(os.path.join(root, candidate)):
        candidate = f"{base}-{n}"
        n += 1
    return os.path.join(root, candidate)


def unique_name(name):
    names = {p.name.lower() for p in all_packs()}
    if name.lower() not in names:
        return name
    n = 2
    while f"{name} ({n})".lower() in names:
        n += 1
    return f"{name} ({n})"


def create(name, minecraft, loader=None, loader_version=None, kind="custom", **extra):
    """A new, empty pack folder. Returns the Pack."""
    folder = unique_folder(name)
    os.makedirs(os.path.join(folder, "mods"), exist_ok=True)
    data = {"formatVersion": 1, "name": unique_name(name), "minecraft": minecraft,
            "loader": loader, "loaderVersion": loader_version, "kind": kind, "created": now()}
    data.update({k: v for k, v in extra.items() if v is not None})
    pack = Pack(folder, data)
    pack.save()
    return pack


def _being_made(pack):
    """Another launcher that is still open is making it right now."""
    pid = pack.data.get("making")
    return (isinstance(pid, int) and pid != os.getpid() and procs.alive(pid)
            and "mcos" in " ".join(procs.cmdline(pid)).lower())


def tidy_unfinished():
    """When the launcher starts: packs that were still downloading when it was closed (or the computer
    turned off) go to the trash folder. One with anything in its saves folder always stays, marked as
    unfinished. Returns the names of those that went."""
    gone = []
    for pack in _every_pack():
        if not pack.data.get("making") or _being_made(pack):
            continue
        try:
            saves = os.listdir(os.path.join(pack.folder, "saves"))
        except FileNotFoundError:
            saves = []
        except OSError:
            saves = None  # can't look: treat it as if there are worlds
        try:
            if saves == []:
                delete(pack)
                gone.append(pack.name)
            else:
                pack.set(making=None, unfinished=True)
        except OSError:
            pass  # it stays hidden; next start tries again
    return gone


def delete(pack):
    """Moves a pack to a trash folder inside the launcher's folder (kept a week)."""
    trash = os.path.join(paths.root(), "trash")
    os.makedirs(trash, exist_ok=True)
    dest = os.path.join(trash, f"{pack.id}-{int(time.time())}")
    shutil.move(pack.folder, dest)
    empty_trash(days=7)


def empty_trash(days=7):
    trash = os.path.join(paths.root(), "trash")
    try:
        for name in os.listdir(trash):
            stamp = name.rsplit("-", 1)[-1]
            if stamp.isdigit() and time.time() - int(stamp) > days * 86400:
                shutil.rmtree(os.path.join(trash, name), ignore_errors=True)
    except OSError:
        pass
