# SPDX-License-Identifier: GPL-3.0-or-later
"""CurseForge mods. Needs MC OS's own API key, which the release build puts in
/usr/share/mcos-launcher/curseforge-api-key (from the repository secret CURSEFORGE_API_KEY);
without it CurseForge stays off."""

import os
import urllib.parse

from . import net, paths

API = "https://api.curseforge.com/v1"
MINECRAFT = 432
CLASS_MODS = 6
CLASS_RESOURCEPACKS = 12
CLASS_SHADERS = 6552
LOADER_TYPES = {"forge": 1, "fabric": 4, "quilt": 5, "neoforge": 6}
KIND_CLASS = {"mods": CLASS_MODS, "resourcepack": CLASS_RESOURCEPACKS, "shaderpack": CLASS_SHADERS}


def api_key():
    key = os.environ.get("MCOS_CURSEFORGE_API_KEY")
    if key:
        return key.strip()
    try:
        with open(paths.data("curseforge-api-key"), encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def available():
    return bool(api_key())


def _get(path, max_age=300):
    return net.cached_json(API + path, max_age, {"x-api-key": api_key()})


def search(query, kind="mods", minecraft=None, loader=None, offset=0, limit=30):
    params = {"gameId": MINECRAFT, "classId": KIND_CLASS[kind], "searchFilter": query or "",
              "index": offset, "pageSize": limit, "sortField": 2, "sortOrder": "desc"}
    if minecraft:
        params["gameVersion"] = minecraft
    if kind == "mods" and loader in LOADER_TYPES:
        params["modLoaderType"] = LOADER_TYPES[loader]
    data = _get("/mods/search?" + urllib.parse.urlencode(params))
    hits = []
    for m in data.get("data", []):
        hits.append({"id": str(m["id"]), "title": m.get("name"), "description": m.get("summary") or "",
                     "icon": (m.get("logo") or {}).get("thumbnailUrl") or "",
                     "downloads": m.get("downloadCount", 0),
                     "author": ", ".join(a.get("name", "") for a in m.get("authors", [])),
                     "url": (m.get("links") or {}).get("websiteUrl") or ""})
    return hits, (data.get("pagination") or {}).get("totalCount", len(hits))


def best_file(mod_id, minecraft, loader=None):
    params = {"gameVersion": minecraft, "pageSize": 50}
    if loader in LOADER_TYPES:
        params["modLoaderType"] = LOADER_TYPES[loader]
    data = _get(f"/mods/{mod_id}/files?" + urllib.parse.urlencode(params))
    files = [f for f in data.get("data", []) if minecraft in (f.get("gameVersions") or [])]
    # release (1) before beta (2) before alpha (3), newest first
    files.sort(key=lambda f: f.get("fileDate", ""), reverse=True)
    files.sort(key=lambda f: f.get("releaseType", 3))
    return files[0] if files else None


def required_mods(file):
    return [str(d["modId"]) for d in file.get("dependencies") or [] if d.get("relationType") == 3]


def sha1_of(file):
    for h in file.get("hashes") or []:
        if h.get("algo") == 1:
            return h.get("value")
    return None


def download_url(file):
    """None when the mod's author doesn't allow other launchers to download it."""
    return file.get("downloadUrl")
