# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi Keybinds and Keybind Profiles: every Fabric/Quilt pack on MC OS gets them, from the
builds.json of the latest MCOperatingSystem/multi-keybinds release (they're not on Modrinth)."""

from . import modrinth, net

REPO = "https://github.com/MCOperatingSystem/multi-keybinds"
MANIFEST = REPO + "/releases/latest/download/builds.json"


def builds():
    try:
        data = net.cached_json(MANIFEST, 1800)
    except net.NetError:
        return []
    version = data.get("mod_version", "")
    out = []
    for b in data.get("builds", []):
        files = []
        for f in b.get("files", []):
            name = f.get("name")
            files.append({"name": name, "url": f.get("url") or f"{REPO}/releases/download/v{version}/{name}",
                          "sha512": f.get("sha512"), "sha1": f.get("sha1")})
        out.append({"minecraft": b.get("minecraft"), "loader": str(b.get("loader", "")).lower(),
                    "files": files, "modrinth_requires": b.get("modrinth_requires") or [], "version": version})
    return out


def find(minecraft, loader, all_builds=None):
    if loader not in ("fabric", "quilt"):
        return None
    all_builds = builds() if all_builds is None else all_builds
    for l in modrinth.mod_loaders(loader):
        for b in all_builds:
            if b["minecraft"] == minecraft and b["loader"] == l:
                return b
    return None


def mod_of(file):
    name = file.lower()
    if not name.endswith(".jar"):
        return None
    for mod in ("multi-keybinds", "keybind-profiles"):
        if name.startswith(mod + "-"):
            return mod
    return None
