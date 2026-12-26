# SPDX-License-Identifier: GPL-3.0-or-later
"""Putting things into packs: mods (with the mods they need), resource packs, shaders, and whole
packs (MC OS packs, Modrinth modpacks, custom packs)."""

import io
import json
import os
import shutil
import zipfile
from concurrent.futures import ThreadPoolExecutor

from . import curseforge, instances, keybinds, mcos_mods, modrinth, net, paths, versions

FABRIC_API = "P7dR8mSH"
QUILTED_FABRIC_API = "qvIfYCYJ"
PACKS_URL = "https://raw.githubusercontent.com/MCOperatingSystem/MC-launcher/main/data/packs.json"


class InstallError(Exception):
    """Something couldn't be put in. The message is for the player."""

    def __init__(self, message, url=None):
        super().__init__(message)
        self.url = url  # a page the player can open to get it by hand


def _noop(*_):
    pass


def folder_for(pack, kind):
    return pack.content_folder(kind)


def loaders_for(pack, kind):
    if kind == "mods":
        return modrinth.mod_loaders(pack.loader)
    if kind == "resourcepack":
        return ["minecraft"]
    return ["iris"]  # shaders: the Iris build of them


def _present(pack):
    ids = pack.project_ids("mods")
    if QUILTED_FABRIC_API in ids:
        ids.add(FABRIC_API)
    return ids


# ---- Modrinth ----

def install_modrinth(pack, project_id, kind="mods", status=_noop, title=None, version=None, _seen=None):
    """Puts a Modrinth project's best version (and, for mods, the mods it needs) into the pack.
    Returns the names of what was added."""
    seen = _seen if _seen is not None else set()
    seen.add(project_id)
    loaders = loaders_for(pack, kind)
    v = version or modrinth.best_version(project_id, loaders, pack.minecraft)
    if not v:
        name = title or modrinth.project(project_id).get("title", project_id)
        what = f"Minecraft {pack.minecraft}" + (f" with {instances.LOADER_NAMES.get(pack.loader)}"
                                                 if kind == "mods" and pack.loader else "")
        raise InstallError(f"{name} doesn't have a version for {what}.")
    f = modrinth.primary_file(v)
    name = title or modrinth.project(project_id).get("title") or f["filename"]
    status(f"Downloading {name}…")
    file = net.safe_name(f["filename"])
    folder = folder_for(pack, kind)
    # an older file of the same project goes
    for old in pack.content(kind):
        if old.get("projectId") == project_id and old["file"] != file:
            pack.delete_file(kind, old["file"])
    net.download(f["url"], os.path.join(folder, file), sha1=f["hashes"].get("sha1"),
                 sha512=f["hashes"].get("sha512"))
    pack.remember(kind, file, name=name, source="modrinth", projectId=project_id, versionId=v["id"],
                  version=v.get("version_number"))
    added = [name]
    if kind == "mods":
        present = _present(pack)
        for dep in modrinth.required_projects(v):
            if dep in present or dep in seen:
                continue
            try:
                added += install_modrinth(pack, dep, "mods", status, _seen=seen)
            except InstallError as e:
                # one file for several loaders lists what each of them needs; the other loaders' don't matter
                if not set(modrinth.project(dep).get("loaders") or loaders) & set(loaders):
                    continue
                raise InstallError(f"{name} needs another mod that can't be put in: {e}") from None
    return added


# ---- CurseForge ----

def install_curseforge(pack, mod_id, kind="mods", status=_noop, title=None, page=None, _seen=None):
    seen = _seen if _seen is not None else set()
    seen.add(mod_id)
    f = curseforge.best_file(mod_id, pack.minecraft, pack.loader if kind == "mods" else None)
    name = title or (f or {}).get("displayName") or mod_id
    if not f:
        raise InstallError(f"{name} doesn't have a version for Minecraft {pack.minecraft}.")
    url = curseforge.download_url(f)
    if not url:
        raise InstallError(f"{name}'s maker doesn't let other launchers download it. Open its page, "
                           f"download it there and drop the file on the pack.", page)
    status(f"Downloading {name}…")
    file = net.safe_name(f["fileName"])
    for old in pack.content(kind):
        if old.get("source") == "curseforge" and old.get("projectId") == mod_id and old["file"] != file:
            pack.delete_file(kind, old["file"])
    net.download(url, os.path.join(folder_for(pack, kind), file), sha1=curseforge.sha1_of(f))
    pack.remember(kind, file, name=title or name, source="curseforge", projectId=mod_id,
                  versionId=str(f["id"]), version=f.get("displayName"))
    added = [title or name]
    if kind == "mods":
        have = {m.get("projectId") for m in pack.content("mods") if m.get("source") == "curseforge"}
        for dep in curseforge.required_mods(f):
            if dep in have or dep in seen:
                continue
            added += install_curseforge(pack, dep, "mods", status, _seen=seen)
    return added


# ---- MC OS mods ----

def install_mcos(pack, mod, status=_noop):
    build = mcos_mods.find_build(mod, pack.minecraft, pack.loader)
    if not build:
        raise InstallError(f"{mod['name']} isn't made for Minecraft {pack.minecraft} with "
                           f"{instances.LOADER_NAMES.get(pack.loader)} yet.")
    status(f"Downloading {mod['name']}…")
    for old in pack.content("mods"):
        if old.get("source") == "mcos" and old.get("projectId") == mod["repo"]:
            pack.delete_file("mods", old["file"])
    for f in build["files"]:
        file = net.safe_name(f["name"])
        net.download(f["url"], os.path.join(folder_for(pack, "mods"), file), sha1=f.get("sha1"),
                     sha512=f.get("sha512"))
        pack.remember("mods", file, name=mod["name"], source="mcos", projectId=mod["repo"],
                      version=mod.get("version"))
    added = [mod["name"]]
    present = _present(pack)
    for dep in build.get("modrinth_requires", []):
        if dep not in present:
            added += install_modrinth(pack, dep, "mods", status)
    return added


def ensure_keybinds(pack, status=_noop, all_builds=None):
    """Every Fabric/Quilt pack has Multi Keybinds and Keybind Profiles (shared keybinds on MC OS)."""
    build = keybinds.find(pack.minecraft, pack.loader, all_builds)
    if not build:
        return []
    have = {keybinds.mod_of(m["file"]): m for m in pack.content("mods") if keybinds.mod_of(m["file"])}
    added = []
    for f in build["files"]:
        mod = keybinds.mod_of(f["name"])
        if mod in have and have[mod]["file"] == f["name"]:
            continue
        status("Adding shared keybinds…")
        if mod in have:
            pack.delete_file("mods", have[mod]["file"])
        net.download(f["url"], os.path.join(folder_for(pack, "mods"), net.safe_name(f["name"])),
                     sha1=f.get("sha1"), sha512=f.get("sha512"))
        pack.remember("mods", f["name"], name=instances.pretty_name(f["name"]).title(), source="mcos",
                      projectId="MCOperatingSystem/multi-keybinds", version=build.get("version"))
        added.append(f["name"])
    present = _present(pack)
    for dep in build.get("modrinth_requires", []):
        if dep not in present:
            added += install_modrinth(pack, dep, "mods", status)
    return added


IRIS = "YL57xq9U"


def ensure_iris(pack, status=_noop):
    """A pack that can run Iris gets it once there are shaders to use."""
    if pack.loader not in ("fabric", "quilt", "neoforge") or IRIS in pack.project_ids("mods"):
        return []
    if not any(not m["disabled"] for m in pack.content("shaderpack")):
        return []
    status("Adding Iris for shaders…")
    return install_modrinth(pack, IRIS, "mods", status)


def add_local_file(pack, path, kind=None):
    """A file the player dropped on the pack."""
    name = os.path.basename(path)
    if kind is None:
        kind = "mods" if name.lower().endswith(".jar") else "resourcepack"
    dest = os.path.join(folder_for(pack, kind), net.safe_name(name))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(path, "rb") as src, open(dest, "wb") as out:
        while block := src.read(1 << 20):
            out.write(block)
    pack.remember(kind, name, name=instances.pretty_name(name), source="file")
    return [name]


# ---- whole packs ----

def mcos_pack_list():
    """The MC OS packs (made by the MC OS team): data/packs.json, the newest from GitHub when online."""
    try:
        data = net.cached_json(PACKS_URL, 600)
        if not isinstance(data, dict) or "packs" not in data:
            raise ValueError
    except (net.NetError, ValueError):
        data = net.read_json(paths.data("packs.json"), {"packs": [], "defaults": [], "categories": []})
    return data


def _required(entry, defaults):
    mods = [m for m in defaults + entry.get("mods", []) if not m.get("optional")]
    return mods


def mcos_pack_versions(entry, defaults, status=_noop):
    """Minecraft versions every required mod of an MC OS pack has a release for, newest first."""
    if entry.get("modrinth"):
        vs = modrinth.versions(entry["modrinth"])
        found = []
        for v in vs:
            for g in v.get("game_versions", []):
                if g not in found:
                    found.append(g)
        return sorted(found, key=versions.version_key, reverse=True)
    loaders = modrinth.mod_loaders(entry.get("loader", "fabric"))
    supported = None
    mods = _required(entry, defaults)
    for i, m in enumerate(mods):
        status(f"Checking mods ({i + 1}/{len(mods)})…")
        ok = set()
        for v in modrinth.versions(m["id"], loaders):
            if v.get("version_type") == "release" or (m.get("allowBeta") and v.get("version_type") == "beta"):
                ok.update(v.get("game_versions", []))
        supported = ok if supported is None else supported & ok
        if not supported:
            return []
    releases = versions.releases()
    return [v for v in releases if v in (supported or set())]


def held_back(entry, defaults, minecraft):
    """When an MC OS pack isn't on the newest Minecraft: {"minecraft": next version, "mods": [names]} of the
    required mods that have no release for it yet (" (only a beta)" when they have a beta), else None."""
    # the next Minecraft up is the one the player is waiting for
    newer = [v for v in versions.releases() if versions.version_key(v) > versions.version_key(minecraft or "0")]
    if not newer:
        return None
    newest = min(newer, key=versions.version_key)
    loaders = modrinth.mod_loaders(entry.get("loader", "fabric"))
    missing = []
    for m in _required(entry, defaults):
        types = {v.get("version_type") for v in modrinth.versions(m["id"], loaders)
                 if newest in v.get("game_versions", [])}
        if "release" in types or (m.get("allowBeta") and "beta" in types):
            continue
        name = m.get("name") or modrinth.project(m["id"]).get("title") or m["id"]
        missing.append(name + (" (only a beta)" if "beta" in types else ""))
    return {"minecraft": newest, "mods": missing} if missing else None


def install_mcos_pack(entry, defaults, minecraft=None, status=_noop):
    """Makes a pack from an MC OS pack entry (packs.json)."""
    if entry.get("modrinth"):
        project = modrinth.project(entry["modrinth"])
        vs = [v for v in modrinth.versions(entry["modrinth"])
              if not minecraft or minecraft in v.get("game_versions", [])]
        if not vs:
            raise InstallError(f"{entry.get('name')} isn't available for Minecraft {minecraft}.")
        pack = install_mrpack(vs[0], project, status, kind="mcos")
        pack.set(mcosPack=entry.get("id"))
        return pack
    loader = entry.get("loader", "fabric")
    if not minecraft:
        options = mcos_pack_versions(entry, defaults, status)
        if not options:
            raise InstallError(f"The mods of {entry.get('name')} don't share a Minecraft version yet.")
        minecraft = options[0]
    status("Getting the mod loader…")
    loader_version = versions.best_loader_version(loader, minecraft)
    if not loader_version:
        raise InstallError(f"There's no {instances.LOADER_NAMES.get(loader)} for Minecraft {minecraft} yet.")
    pack = instances.create(entry.get("name") or entry.get("id", "MC OS pack"), minecraft, loader, loader_version,
                            kind="mcos", mcosPack=entry.get("id"), followMinecraft=True, autoUpdate=True,
                            description=entry.get("description"))
    try:
        seen = set()
        mods = defaults + entry.get("mods", [])
        for i, m in enumerate(mods):
            # one progress bar for the whole pack rather than every mod's name
            status(f"Downloading mods ({i}/{len(mods)})…")
            if m["id"] in _present(pack) or m["id"] in seen:
                continue
            try:
                install_modrinth(pack, m["id"], "mods", _noop, title=m.get("name"), _seen=seen)
            except InstallError:
                if not m.get("optional"):
                    raise
        status(f"Downloading mods ({len(mods)}/{len(mods)})…")
        ensure_keybinds(pack, _noop)
        try:
            pack.set(heldBack=held_back(entry, defaults, minecraft))
        except net.NetError:
            pass
    except BaseException:
        net.rmtree(pack.folder)
        raise
    return pack


def read_mrpack(raw):
    """(zip, index, minecraft, loader, loader version) of a .mrpack file's bytes."""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        index = json.loads(z.read("modrinth.index.json").decode("utf-8"))
    except (zipfile.BadZipFile, KeyError, ValueError):
        raise InstallError("That isn't a Modrinth modpack (.mrpack), or the file is damaged.") from None
    deps = index.get("dependencies", {})
    minecraft = deps.get("minecraft")
    loader, loader_version = None, None
    for key, name in (("fabric-loader", "fabric"), ("quilt-loader", "quilt"), ("neoforge", "neoforge"),
                      ("forge", "forge")):
        if deps.get(key):
            loader, loader_version = name, deps[key]
    if not minecraft:
        raise InstallError("The modpack doesn't say which Minecraft version it's for.")
    return z, index, minecraft, loader, loader_version


def install_mrpack(version, project=None, status=_noop, kind="modrinth", raw=None):
    """Makes a pack from a Modrinth modpack version (.mrpack), or from a file's bytes (raw)."""
    if raw is None:
        f = modrinth.primary_file(version)
        status("Downloading the modpack…")
        raw = net.get_bytes(f["url"], timeout=120)
    z, index, minecraft, loader, loader_version = read_mrpack(raw)
    version = version or {}
    name = (project or {}).get("title") or index.get("name") or "Modpack"
    pack = instances.create(name, minecraft, loader, loader_version, kind=kind,
                            source={"projectId": version.get("project_id"), "versionId": version.get("id"),
                                    "version": version.get("version_number") or index.get("versionId")},
                            description=(project or {}).get("description") or index.get("summary"),
                            autoUpdate=False)
    try:
        files = [x for x in index.get("files", []) if (x.get("env") or {}).get("client") != "unsupported"]
        root = os.path.realpath(pack.folder)
        # resource packs and shaders go to the folder every pack shares
        roots = [root] + [os.path.realpath(instances.shared_folder(k)) for k in instances.SHARED_KINDS]

        def inside(dest):
            return any(dest.startswith(r + os.sep) for r in roots)
        jobs = []
        for x in files:
            dest = os.path.realpath(os.path.join(pack.folder, x["path"]))
            if not inside(dest):
                raise InstallError("The modpack has a file that would go outside its folder; not installed.")
            jobs.append((x, dest))
        done = [0]

        def get(job):
            x, dest = job
            last = None
            for url in x.get("downloads") or []:
                try:
                    net.download(url, dest, sha1=x.get("hashes", {}).get("sha1"),
                                 sha512=x.get("hashes", {}).get("sha512"))
                    break
                except net.NetError as e:
                    last = e
            else:
                raise last or InstallError(f"{os.path.basename(dest)} has nowhere to download it from.")
            done[0] += 1
            status(f"Downloading mods ({done[0]}/{len(jobs)})…")
            rel = os.path.relpath(dest, pack.folder).split(os.sep)
            kind_of = {"mods": "mods", "resourcepacks": "resourcepack", "shaderpacks": "shaderpack"}.get(rel[0])
            return kind_of, rel, x

        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(get, jobs))
        content = pack.data.setdefault("content", [])
        for kind_of, rel, x in results:
            if kind_of and len(rel) == 2:
                content.append({"type": kind_of, "file": rel[1], "source": "pack"})
        status("Unpacking…")
        for prefix in ("overrides/", "client-overrides/"):
            for member in z.infolist():
                if not member.filename.startswith(prefix) or member.is_dir():
                    continue
                rel = member.filename[len(prefix):]
                dest = os.path.realpath(os.path.join(pack.folder, rel))
                if not inside(dest):
                    continue
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with z.open(member) as src, open(dest, "wb") as out:
                    out.write(src.read())
        pack.save()
        icon = (project or {}).get("icon_url")
        if icon:
            try:
                with open(os.path.join(pack.folder, "mcos-icon.png"), "wb") as out:
                    out.write(net.get_bytes(icon))
            except (net.NetError, OSError):
                pass
        ensure_keybinds(pack, status)
    except BaseException:
        net.rmtree(pack.folder)
        raise
    return pack


def install_mrpack_file(path, status=_noop):
    """A new pack from a .mrpack file on the computer."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise InstallError(f"Couldn't read that file: {e.strerror}.") from None
    return install_mrpack(None, None, status, raw=raw)


# ---- putting a whole modpack into a pack that already exists ----

def can_merge(pack, minecraft, loader):
    """None when a modpack for this Minecraft and loader fits the pack, else why not."""
    fits = loader in (None, pack.loader) or (pack.loader == "quilt" and loader == "fabric")
    if minecraft == pack.minecraft and fits:
        return None
    what = f"Minecraft {minecraft}" + (f" with {instances.LOADER_NAMES.get(loader, loader)}" if loader else "")
    return f"That modpack is for {what}, but {pack.name} is {pack.describe()}."


def merge_modrinth_pack(pack, project_id, title=None, status=_noop):
    """Merges the right version of a Modrinth modpack into the pack."""
    status("Finding the right version…")
    v = modrinth.best_version(project_id, modrinth.mod_loaders(pack.loader) or None, pack.minecraft)
    if not v:
        raise InstallError(f"{title or 'That modpack'} doesn't have a version for {pack.describe()}.")
    status("Downloading the modpack…")
    raw = net.get_bytes(modrinth.primary_file(v)["url"], timeout=120)
    return merge_mrpack(pack, raw, status, title=title, source={"projectId": project_id, "versionId": v["id"]})


def merge_mrpack_file(pack, path, status=_noop):
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise InstallError(f"Couldn't read that file: {e.strerror}.") from None
    return merge_mrpack(pack, raw, status, title=os.path.basename(path))


def merge_mrpack(pack, raw, status=_noop, title=None, source=None):
    """Adds a modpack's mods, resource packs, shaders and settings to an existing pack.
    A mod both have: the newer version stays. Files the pack already has (settings) stay as they are.
    Returns {"added": n, "newer": n, "kept": n}."""
    from . import crash
    z, index, minecraft, loader, _ = read_mrpack(raw)
    why = can_merge(pack, minecraft, loader)
    if why:
        raise InstallError(why)
    title = title or index.get("name") or "the modpack"
    root = os.path.realpath(pack.folder)
    work = os.path.join(pack.folder, ".mcos-merge")
    net.rmtree(work)
    os.makedirs(work)
    roots = [root] + [os.path.realpath(instances.shared_folder(k)) for k in instances.SHARED_KINDS]

    def safe(rel):
        dest = os.path.realpath(os.path.join(pack.folder, rel))
        return dest if any(dest.startswith(r + os.sep) for r in roots) and ".mcos-merge" not in rel else None

    staged = []  # (rel path, file in work)
    try:
        files = [x for x in index.get("files", []) if (x.get("env") or {}).get("client") != "unsupported"]
        done = [0]

        def get(x):
            if not safe(x["path"]):
                return None
            tmp = os.path.join(work, "files", x["path"])
            last = None
            for url in x.get("downloads") or []:
                try:
                    net.download(url, tmp, sha1=x.get("hashes", {}).get("sha1"),
                                 sha512=x.get("hashes", {}).get("sha512"))
                    break
                except net.NetError as e:
                    last = e
            else:
                raise last or InstallError(f"{os.path.basename(x['path'])} has nowhere to download it from.")
            done[0] += 1
            status(f"Downloading mods ({done[0]}/{len(files)})…")
            return x["path"], tmp

        with ThreadPoolExecutor(6) as pool:
            staged += [r for r in pool.map(get, files) if r]
        for prefix in ("overrides/", "client-overrides/"):
            for member in z.infolist():
                if not member.filename.startswith(prefix) or member.is_dir():
                    continue
                rel = member.filename[len(prefix):]
                if not rel or not safe(rel):
                    continue
                tmp = os.path.join(work, "over", rel)
                os.makedirs(os.path.dirname(tmp), exist_ok=True)
                with z.open(member) as src, open(tmp, "wb") as out:
                    shutil.copyfileobj(src, out)
                staged.append((rel, tmp))

        status("Merging…")
        for k in instances.SHARED_KINDS:
            pack.content_folder(k)
        have = {}
        for m in pack.content("mods"):
            for i in crash.read_jar(m["path"], classes=False).ids:
                have.setdefault(i, m)
        counts = {"added": 0, "newer": 0, "kept": 0}
        for rel, tmp in staged:
            parts = rel.replace("\\", "/").split("/")
            dest = safe(rel)
            if parts[0] == "mods" and len(parts) == 2 and parts[1].lower().endswith(".jar"):
                new = crash.read_jar(tmp, classes=False)
                old = next((have[i] for i in new.ids if i in have), None)
                if old:
                    old_version = crash.read_jar(old["path"], classes=False).version
                    if crash.compare_versions(new.version, old_version) <= 0:
                        counts["kept"] += 1
                        continue
                    pack.delete_file("mods", old["file"])
                    counts["newer"] += 1
                else:
                    counts["added"] += 1
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.move(tmp, dest)
                pack.remember("mods", parts[1], source="pack")
                for i in new.ids:
                    have[i] = {"file": parts[1], "path": dest}
                continue
            if os.path.exists(dest):
                continue  # the pack's own settings, resource packs... stay
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(tmp, dest)
            if parts[0] in ("resourcepacks", "shaderpacks") and len(parts) == 2:
                counts["added"] += 1
        merged = pack.data.get("merged", [])
        merged.append(dict(source or {}, name=title))
        pack.set(merged=merged)
        status(f"Merged {title}.")
        return counts
    finally:
        net.rmtree(work)


def install_custom(name, minecraft, loader=None, loader_version=None, status=_noop):
    if loader and not loader_version:
        status("Getting the mod loader…")
        loader_version = versions.best_loader_version(loader, minecraft)
        if not loader_version:
            raise InstallError(f"There's no {instances.LOADER_NAMES.get(loader)} for Minecraft {minecraft}.")
    pack = instances.create(name, minecraft, loader, loader_version, kind="custom", followMinecraft=False,
                            autoUpdate=loader in ("fabric", "quilt"))
    try:
        if loader in ("fabric", "quilt"):
            ensure_keybinds(pack, status)
    except net.NetError:
        pass  # the keybind mods come with the next update check
    return pack
