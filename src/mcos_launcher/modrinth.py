# SPDX-License-Identifier: GPL-3.0-or-later
"""Modrinth: mods, modpacks, resource packs and shaders."""

import json
import urllib.parse

from . import net

API = "https://api.modrinth.com/v2"

KIND_TO_TYPE = {"mods": "mod", "modpack": "modpack", "resourcepack": "resourcepack", "shaderpack": "shader"}


def mod_loaders(loader):
    """The Modrinth loaders whose mods run on a pack's loader."""
    return {"quilt": ["quilt", "fabric"], None: []}.get(loader, [loader])


def _q(value):
    return urllib.parse.quote(json.dumps(value))


def search(query, kind="mods", minecraft=None, loader=None, offset=0, limit=30, sort="relevance"):
    """[{id, slug, title, description, icon, downloads, author}], total"""
    facets = [[f"project_type:{KIND_TO_TYPE[kind]}"]]
    if minecraft:
        facets.append([f"versions:{minecraft}"])
    if kind in ("mods", "modpack") and loader:
        facets.append([f"categories:{l}" for l in mod_loaders(loader)])
    if kind == "shaderpack":
        facets.append(["categories:iris"])  # MC OS plays shaders with Iris
    url = (f"{API}/search?query={urllib.parse.quote(query or '')}&facets={_q(facets)}"
           f"&offset={offset}&limit={limit}&index={sort}")
    data = net.cached_json(url, 300)
    hits = [{"id": h["project_id"], "slug": h.get("slug"), "title": h.get("title") or h.get("slug"),
             "description": h.get("description") or "", "icon": h.get("icon_url") or "",
             "downloads": h.get("downloads", 0), "author": h.get("author") or "",
             "versions": h.get("versions") or [], "categories": h.get("categories") or []}
            for h in data.get("hits", [])]
    return hits, data.get("total_hits", len(hits))


def project(project_id):
    return net.cached_json(f"{API}/project/{urllib.parse.quote(project_id)}", 600)


def projects(ids):
    if not ids:
        return []
    return net.cached_json(f"{API}/projects?ids={_q(sorted(ids))}", 600)


def versions(project_id, loaders=None, minecraft=None):
    """A project's versions, newest first."""
    url = f"{API}/project/{urllib.parse.quote(project_id)}/version"
    params = []
    if loaders:
        params.append(f"loaders={_q(loaders)}")
    if minecraft:
        params.append(f"game_versions={_q([minecraft])}")
    if params:
        url += "?" + "&".join(params)
    return net.cached_json(url, 300)


def version(version_id):
    return net.cached_json(f"{API}/version/{urllib.parse.quote(version_id)}", 3600)


def primary_file(v):
    files = v.get("files") or []
    for f in files:
        if f.get("primary"):
            return f
    return files[0] if files else None


def best_version(project_id, loaders, minecraft, allow_beta=True):
    """The newest release for this Minecraft and loader (a beta when there's no release)."""
    vs = [v for v in versions(project_id, loaders, minecraft) if primary_file(v)]
    if loaders:
        vs = [v for v in vs if set(v.get("loaders", [])) & set(loaders)]
    vs = [v for v in vs if minecraft in v.get("game_versions", [])] if minecraft else vs
    for wanted in (("release",), ("release", "beta") if allow_beta else ("release",), ("release", "beta", "alpha")):
        for v in vs:
            if v.get("version_type", "release") in wanted:
                return v
    return None


def required_projects(v):
    return [d["project_id"] for d in v.get("dependencies") or []
            if d.get("dependency_type") == "required" and d.get("project_id")]


def by_hashes(sha1s):
    """{sha1: version} for files Modrinth knows."""
    if not sha1s:
        return {}
    return net.post_json(f"{API}/version_files", {"hashes": list(sha1s), "algorithm": "sha1"}) or {}


def updates(sha1s, loaders, minecraft):
    """{sha1: newest version for this Minecraft and loaders} for files Modrinth knows."""
    if not sha1s:
        return {}
    return net.post_json(f"{API}/version_files/update",
                         {"hashes": list(sha1s), "algorithm": "sha1", "loaders": loaders,
                          "game_versions": [minecraft]}) or {}


def game_versions():
    """Minecraft releases Modrinth knows, newest first."""
    data = net.cached_json(f"{API}/tag/game_version", 3600)
    return [v["version"] for v in data if v.get("version_type") == "release"]
