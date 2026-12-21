# SPDX-License-Identifier: GPL-3.0-or-later
"""MC OS mods: the mods in the MCOperatingSystem GitHub organisation (never anyone else's).

The quick source is the MCOS Store's list (made by the store's CI, on raw.githubusercontent.com,
which has no rate limit); GitHub's API is the fallback. A repo is a mod when its latest release
has .jar files and no app packages (or it has the minecraft-mod topic); mcos-hidden hides it.
Builds come from the release's builds.json, or from jar names NAME-VERSION+MINECRAFT-LOADER.jar."""

import re
from concurrent.futures import ThreadPoolExecutor

from . import modrinth, net

ORG = "MCOperatingSystem"
API = "https://api.github.com"
INDEX = "https://raw.githubusercontent.com/Kinggregv2/MCOS-store/index/index.json"
JAR_NAME = re.compile(r"^.+?-[^-+]+\+(.+)-([A-Za-z]+)\.jar$")
GH_HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


def _builds(release, builds_json):
    assets = {a.get("name"): a for a in release.get("assets", [])}
    builds = []
    if isinstance(builds_json, dict) and builds_json.get("builds"):
        for b in builds_json["builds"]:
            files = []
            for f in b.get("files", []):
                a = assets.get(f.get("name"))
                if a:
                    files.append({"name": a["name"], "url": a["browser_download_url"],
                                  "sha512": f.get("sha512"), "sha1": f.get("sha1"), "size": a.get("size")})
            if files and b.get("minecraft"):
                builds.append({"minecraft": b["minecraft"], "loader": str(b.get("loader", "")).lower(),
                               "files": files, "modrinth_requires": b.get("modrinth_requires") or []})
        return builds
    by_key = {}
    for a in release.get("assets", []):
        m = JAR_NAME.match(a.get("name", ""))
        if not m:
            continue
        key = (m.group(1), m.group(2).lower())
        by_key.setdefault(key, {"minecraft": key[0], "loader": key[1], "files": [], "modrinth_requires": []})
        by_key[key]["files"].append({"name": a["name"], "url": a["browser_download_url"], "size": a.get("size")})
    return list(by_key.values())


def is_mod(release, topics):
    if "minecraft-mod" in topics:
        return True
    has_jar = False
    for a in release.get("assets", []):
        name = a.get("name", "").lower()
        if name.endswith((".rpm", ".deb")) or re.search(r"\.pkg\.tar\.(zst|xz|gz)$", name):
            return False
        has_jar |= name.endswith(".jar")
    return has_jar


def _mod(item, release, builds_json):
    return {"repo": item.get("full_name"), "name": item.get("name"), "description": item.get("description") or "",
            "url": item.get("html_url"), "version": release.get("tag_name"), "icon": item.get("cover_url") or "",
            "builds": _builds(release, builds_json)}


def _from_index():
    try:
        index = net.cached_json(INDEX, 120)
    except net.NetError:
        return None
    if not isinstance(index, dict) or not isinstance(index.get("mods"), list):
        return None
    mods = []
    for item in index.get("mods", []) + index.get("launcher_mods", []):
        release = item.get("release") if isinstance(item.get("release"), dict) else None
        if not release or "mcos-hidden" in (item.get("topics") or []):
            continue
        builds_json = item.get("builds_json") if item.get("builds_tag") == release.get("tag_name") else None
        if builds_json is None:
            a = next((a for a in release.get("assets", []) if a.get("name") == "builds.json"), None)
            if a:
                try:
                    builds_json = net.cached_json(a["browser_download_url"], 600)
                except net.NetError:
                    builds_json = None
        mod = _mod(item, release, builds_json)
        if mod["builds"]:
            mods.append(mod)
    return mods


def _from_api():
    repos = []
    for page in range(1, 11):
        part = net.cached_json(f"{API}/orgs/{ORG}/repos?per_page=100&page={page}", 600, GH_HEADERS)
        repos += part
        if len(part) < 100:
            break

    def one(repo):
        topics = repo.get("topics") or []
        if repo.get("archived") or repo.get("disabled") or "mcos-hidden" in topics:
            return None
        try:
            release = net.cached_json(f"{API}/repos/{repo['full_name']}/releases/latest", 600, GH_HEADERS)
        except net.NetError:
            return None
        if not is_mod(release, topics):
            return None
        a = next((a for a in release.get("assets", []) if a.get("name") == "builds.json"), None)
        builds_json = None
        if a:
            try:
                builds_json = net.cached_json(a["browser_download_url"], 600)
            except net.NetError:
                pass
        mod = _mod(repo, release, builds_json)
        return mod if mod["builds"] else None

    with ThreadPoolExecutor(8) as pool:
        return [m for m in pool.map(one, repos) if m]


def all_mods():
    mods = _from_index()
    if mods is None:
        mods = _from_api()
    return sorted(mods, key=lambda m: m["name"].lower())


def find_build(mod, minecraft, loader):
    for l in modrinth.mod_loaders(loader):
        for b in mod["builds"]:
            if b["minecraft"] == minecraft and b["loader"] == l:
                return b
    return None


def mods_for(minecraft, loader, query=""):
    q = (query or "").strip().lower()
    return [m for m in all_mods() if find_build(m, minecraft, loader)
            and (not q or q in m["name"].lower() or q in m["description"].lower())]
