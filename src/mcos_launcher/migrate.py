# SPDX-License-Identifier: GPL-3.0-or-later
"""Packs made by the old launcher (the ATLauncher fork, same folder) keep working: their folders
stay where they are (same worlds, same Prism instance) and get an mcos-pack.json."""

import datetime
import os
import shutil

from . import instances, net, paths


def _loader(launcher):
    lv = launcher.get("loaderVersion")
    if not isinstance(lv, dict):
        return None, None
    t = str(lv.get("type") or "").lower().replace(" ", "")
    return (t or None), lv.get("version")


def _time(value):
    """ATLauncher saved lastPlayed as an ISO time or as seconds/millis."""
    if isinstance(value, (int, float)):
        secs = value / 1000 if value > 1e11 else value
        return datetime.datetime.fromtimestamp(secs, datetime.timezone.utc).isoformat(timespec="seconds")
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and "seconds" in value:
        return _time(value["seconds"])
    return None


def convert(folder):
    """Writes mcos-pack.json for an old launcher pack. Returns the Pack, or None."""
    old = net.read_json(os.path.join(folder, "instance.json"))
    if not isinstance(old, dict) or not isinstance(old.get("launcher"), dict):
        return None
    launcher = old["launcher"]
    minecraft = old.get("id")
    if not minecraft:
        return None
    loader, loader_version = _loader(launcher)
    kind = "imported"
    if launcher.get("modrinthProject") or launcher.get("modrinthManifest"):
        kind = "modrinth"
    elif launcher.get("vanillaInstance"):
        kind = "custom"
    content = []
    for m in launcher.get("mods") or []:
        if not isinstance(m, dict) or not m.get("file"):
            continue
        t = {"mods": "mods", "resourcepack": "resourcepack", "shaderpack": "shaderpack"}.get(m.get("type"))
        if not t:
            continue
        entry = {"type": t, "file": m["file"], "name": m.get("name") or instances.pretty_name(m["file"])}
        mp = m.get("modrinthProject") if isinstance(m.get("modrinthProject"), dict) else None
        mv = m.get("modrinthVersion") if isinstance(m.get("modrinthVersion"), dict) else None
        if mp and mp.get("id"):
            entry.update(source="modrinth", projectId=mp["id"])
            if mv and mv.get("id"):
                entry.update(versionId=mv["id"], version=mv.get("version_number") or m.get("version"))
        elif m.get("curseForgeProjectId"):
            entry.update(source="curseforge", projectId=str(m["curseForgeProjectId"]),
                         versionId=str(m.get("curseForgeFileId") or "") or None)
        elif m.get("mcosRepo"):
            entry.update(source="mcos", projectId=m["mcosRepo"], version=m.get("mcosVersion"))
        content.append({k: v for k, v in entry.items() if v is not None})
        # old launcher kept turned-off mods in disabledmods/; this one uses NAME.disabled in place
        if m.get("disabled"):
            src = os.path.join(folder, "disabledmods", m["file"])
            dest_dir = os.path.join(folder, instances.CONTENT_FOLDERS[t])
            if os.path.isfile(src):
                os.makedirs(dest_dir, exist_ok=True)
                shutil.move(src, os.path.join(dest_dir, m["file"] + ".disabled"))
    data = {
        "formatVersion": 1,
        "name": launcher.get("name") or os.path.basename(folder),
        "minecraft": minecraft,
        "loader": loader,
        "loaderVersion": loader_version,
        "kind": kind,
        "created": instances.now(),
        "memory": launcher.get("maximumMemory"),
        "java": launcher.get("mcosJavaPath"),
        "autoUpdate": launcher.get("autoUpdate"),
        "followMinecraft": bool(launcher.get("vanillaInstance")),
        "lastPlayed": _time(launcher.get("lastPlayed")),
        "description": launcher.get("description"),
        "content": content,
        "importedFrom": "atlauncher",
    }
    data = {k: v for k, v in data.items() if v is not None}
    pack = instances.Pack(folder, data)
    pack.save()
    return pack


def run():
    """Converts every old pack that hasn't been yet. Returns how many."""
    root = paths.instances()
    count = 0
    try:
        names = os.listdir(root)
    except OSError:
        return 0
    for name in names:
        folder = os.path.join(root, name)
        if (os.path.isfile(os.path.join(folder, "instance.json"))
                and not os.path.isfile(os.path.join(folder, instances.FILE))):
            try:
                if convert(folder):
                    count += 1
            except OSError:
                continue
    return count
