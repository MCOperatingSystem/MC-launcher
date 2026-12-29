# SPDX-License-Identifier: GPL-3.0-or-later
"""Things every pack shares: screenshots, Flashback, resource packs, shaders, Minecraft's options and keybinds."""

import json
import os
import re
import shutil
import subprocess

from . import instances, keybinds, osdep, paths

# the keybind mods' files, and the mod that writes each
KEYBIND_FILES = {"keybindprofiles.json": "keybind-profiles", "multikeybinds.json": "multi-keybinds"}


def pictures_dir():
    if not osdep.LINUX:
        return osdep.pictures_dir()
    try:
        out = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        out = ""
    home = os.path.expanduser("~")
    return out if out and os.path.normpath(out) != home else os.path.join(home, "Pictures")


def screenshots_dir():
    """Every pack's screenshots, in the player's Pictures folder."""
    return os.path.join(pictures_dir(), "Minecraft")


def flashback_dir():
    """Every pack's Flashback replays."""
    return os.path.join(paths.root(), "shared", "flashback")


def keybinds_dir():
    return os.path.join(paths.root(), "shared", "keybinds")


def _merge_into(src, dest):
    """Moves everything in src into dest (a name already there gets a number)."""
    for name in os.listdir(src):
        s = os.path.join(src, name)
        d = os.path.join(dest, name)
        if os.path.isdir(s) and os.path.isdir(d) and not osdep.is_link(d):
            _merge_into(s, d)
            shutil.rmtree(s, ignore_errors=True)
            continue
        base, ext = os.path.splitext(name)
        n = 2
        while os.path.lexists(d):
            d = os.path.join(dest, f"{base} ({n}){ext}")
            n += 1
        shutil.move(s, d)


def link_folder(pack_folder, name, target):
    """Makes pack_folder/name the shared folder `target`; what was in the pack's own folder moves there."""
    os.makedirs(target, exist_ok=True)
    path = os.path.join(pack_folder, name)
    if osdep.is_link(path):
        if osdep.same_path(path, target):
            return
        os.unlink(path)
    elif os.path.isdir(path):
        _merge_into(path, target)
        shutil.rmtree(path, ignore_errors=True)
    elif os.path.exists(path):
        return  # a file with that name: leave it alone
    osdep.link(target, path)


def link_folders(pack):
    link_folder(pack.folder, "screenshots", screenshots_dir())
    link_folder(pack.folder, "flashback", flashback_dir())
    for kind in instances.SHARED_KINDS:
        pack.share(kind)


# ---- resource packs: every one is turned on in every pack ----

def _pack_list(line):
    try:
        value = json.loads(line.split(":", 1)[1])
        return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []
    except ValueError:
        return []


def resource_packs_on(pack):
    """Turns on, in this pack, every shared resource pack it hasn't seen yet. One the player turned off
    in the game stays off."""
    folder = instances.shared_folder("resourcepack")
    try:
        names = sorted(n for n in os.listdir(folder)
                       if n.lower().endswith(".zip") or os.path.isdir(os.path.join(folder, n)))
    except OSError:
        names = []
    seen = set(pack.data.get("resourcePacksSeen", []))
    new = ["file/" + n for n in names if n not in seen]
    if not new:
        return
    options = os.path.join(pack.folder, "options.txt")
    lines = _read_lines(options) or []
    i = next((i for i, l in enumerate(lines) if l.startswith("resourcePacks:")), None)
    current = _pack_list(lines[i]) if i is not None else ["vanilla"]
    # last in the list wins, so a new texture pack goes on top
    wanted = current + [n for n in new if n not in current]
    line = "resourcePacks:" + json.dumps(wanted, separators=(",", ":"))
    if i is None:
        lines.append(line)
    else:
        lines[i] = line
    os.makedirs(pack.folder, exist_ok=True)
    _write_lines(options, lines)
    pack.set(resourcePacksSeen=sorted(seen | set(names)))


# ---- Minecraft's options (FOV, video, sound, controls, language, chat...) and keybinds ----

# what stays each pack's own: the file's format version, and which resource packs are on
NOT_SHARED = {"version", "resourcePacks", "incompatibleResourcePacks"}
OPTION_LINE = re.compile(r"^([A-Za-z0-9_.\-]+):")


def _shared_option(line):
    m = OPTION_LINE.match(line)
    return m.group(1) if m and m.group(1) not in NOT_SHARED else None


def _stored_options(store):
    lines = _read_lines(os.path.join(store, "options.txt"))
    if lines is None:  # before all options were shared, only the keybinds were
        lines = _read_lines(os.path.join(store, "options-keys.txt")) or []
    return {k: line for line in lines if (k := _shared_option(line))}


def _read_lines(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        return None


def _write_lines(path, lines):
    tmp = path + ".mcos-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, path)


# In a pack's folder: what its options and keybinds looked like when they were last the same as
# everyone's, to tell whether the player changed something since.
PLAYING = ".mcos-playing"


def _settings_state(pack):
    """When this pack's options and keybinds were last written, as [time, size] of each file."""
    state = []
    for path in [os.path.join(pack.folder, "options.txt")] + \
            [os.path.join(pack.folder, "config", name) for name in KEYBIND_FILES]:
        try:
            st = os.stat(path)
            state.append([st.st_mtime_ns, st.st_size])
        except OSError:
            state.append(None)
    return state


def playing(pack):
    """The pack is about to start (its options are ready): keybinds_out is due, even if the launcher
    is closed before the game."""
    with open(os.path.join(pack.folder, PLAYING), "w", encoding="utf-8") as f:
        json.dump(_settings_state(pack), f)


def collect_unsaved():
    """Saves the options and keybinds of games the launcher didn't see end: it was closed while they
    ran, the PC was shut down, the next game starts right after the last one was quit, or it was
    started from Prism itself."""
    waiting = []
    for pack in instances.all_packs():
        try:
            with open(os.path.join(pack.folder, PLAYING), encoding="utf-8") as f:
                before = json.load(f)
        except (OSError, ValueError):
            continue
        state = _settings_state(pack)
        if state != before:
            waiting.append((max((s[0] for s in state if s), default=0), pack))
    for _, pack in sorted(waiting, key=lambda w: w[0]):  # the last change wins
        keybinds_out(pack)


def keybinds_in(pack):
    """Before a pack plays: the options and keybinds last saved from any pack. Options this pack's
    Minecraft doesn't know are added too; it ignores them."""
    try:
        collect_unsaved()
    except OSError:
        pass
    store = keybinds_dir()
    shared = _stored_options(store)
    if shared:
        options = os.path.join(pack.folder, "options.txt")
        lines = _read_lines(options)
        if lines is None:
            lines = []
        out, done = [], set()
        for line in lines:
            k = _shared_option(line)
            if k in shared:
                out.append(shared[k])
                done.add(k)
            else:
                out.append(line)
        out += [v for k, v in shared.items() if k not in done]
        if not any(l.startswith("version:") for l in out):
            # a new pack: say which Minecraft wrote the options, so a newer one upgrades them right
            stored = _read_lines(os.path.join(store, "options-version.txt")) or []
            out = [l for l in stored if l.startswith("version:")][:1] + out
        if out != lines:
            os.makedirs(pack.folder, exist_ok=True)
            _write_lines(options, out)
    config = os.path.join(pack.folder, "config")
    for name in KEYBIND_FILES:
        src = os.path.join(store, name)
        if os.path.isfile(src):
            os.makedirs(config, exist_ok=True)
            shutil.copyfile(src, os.path.join(config, name))


def fullscreen_by_default(pack):
    """Minecraft always starts fullscreen (F11 still leaves it while playing). Its own options file
    says "fullscreen:false" from the first start on, so the line is set every time."""
    options = os.path.join(pack.folder, "options.txt")
    lines = _read_lines(options) or []
    out = [l for l in lines if not l.startswith("fullscreen:")] + ["fullscreen:true"]
    if out != lines:
        os.makedirs(pack.folder, exist_ok=True)
        _write_lines(options, out)


def _keybind_mods(pack):
    return {keybinds.mod_of(m["file"]) for m in pack.content("mods") if not m["disabled"]}


def _keys_into_profile(path, keys):
    """Keys changed in a pack without Keybind Profiles go into the profile in use too: packs with the
    mod take their keys from the profile, not from Minecraft's options."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        profiles = data["profiles"]
        profile = next((p for p in profiles if p["name"] == data.get("active")), profiles[0])
        profile["keys"].update(keys)
    except (OSError, ValueError, LookupError, TypeError, AttributeError):
        return  # no profiles yet: the mod makes one from Minecraft's options
    _write_lines(path, [json.dumps(data, indent=2)])


def keybinds_out(pack):
    """After a pack played: its options and keybinds become everyone's."""
    store = keybinds_dir()
    os.makedirs(store, exist_ok=True)
    changed = {}
    lines = _read_lines(os.path.join(pack.folder, "options.txt"))
    if lines:
        mine = {k: line for line in lines if (k := _shared_option(line))}
        if mine:
            merged = _stored_options(store)
            changed = {k[4:]: line.split(":", 1)[1] for k, line in mine.items()
                       if k.startswith("key_") and merged.get(k, line) != line}
            merged.update(mine)  # options only other versions have stay too
            _write_lines(os.path.join(store, "options.txt"), list(merged.values()))
            version = [l for l in lines if l.startswith("version:")][:1]
            if version:
                _write_lines(os.path.join(store, "options-version.txt"), version)
    mods = _keybind_mods(pack)
    for name, mod in KEYBIND_FILES.items():
        src = os.path.join(pack.folder, "config", name)
        if mod in mods and os.path.isfile(src):  # without the mod it's only the copy from keybinds_in
            shutil.copyfile(src, os.path.join(store, name))
    if changed and "keybind-profiles" not in mods:
        _keys_into_profile(os.path.join(store, "keybindprofiles.json"), changed)
    playing(pack)  # what changes from now on (a second copy may still be open) counts again
