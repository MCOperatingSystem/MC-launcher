# SPDX-License-Identifier: GPL-3.0-or-later
"""The launcher on a phone: the same packs, mods and crash reader as on the computer. The game itself
is started by Amethyst (see android/), through org.mcos.launcher.Game."""

import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import phone

HOME = os.path.join(phone.files, "minecraft")          # (Amethyst keeps the game's files in the same folder)
os.environ["MCOS_LAUNCHER_HOME"] = HOME
os.environ["MCOS_LAUNCHER_DATA"] = os.path.join(phone.data, "launcher")
os.makedirs(HOME, exist_ok=True)

from mcos_launcher import content, crash, instances, mcos_mods, modrinth, net, shared, updater, versions  # noqa: E402

GAME = os.path.join(HOME, ".minecraft")
PLAYING = os.path.join(HOME, "mcos-playing.json")       # the pack that was started last
EXIT = os.path.join(HOME, "mcos-exit.json")             # written when the game stops with an error (ExitActivity)
TOUCH = "U7KwGAnT"                                      # TouchController: move and tap like in Minecraft for phones
# these talk to a computer's graphics driver directly; phones only have OpenGL through a translator
NOT_ON_PHONES = {"AANobbMI": "Sodium", "PtjYWJkn": "Sodium Extra", "YL57xq9U": "Iris Shaders", "4das1Fjq": "Flashback"}
KINDS = ("mods", "resourcepack", "shaderpack")
_one = threading.Lock()                                 # one long job at a time


def _plain(text):
    return str(text).replace("the computer", "the phone").replace("your computer", "your phone")


def _tell(text):
    part = re.search(r"\((\d+)/(\d+)\)", text)
    part = int(part[1]) / max(1, int(part[2])) if part else None
    text = re.sub(r" \(\d+/\d+\)", "", text)
    phone.emit("work", {"text": text, "part": part})
    phone.busy(text.rstrip("…"), part)


class _Work:
    """A long job: shown in the notification, its errors in plain words."""

    def __enter__(self):
        if not _one.acquire(blocking=False):
            raise phone.Problem("Something else is still being downloaded. Wait until that is done.")

    def __exit__(self, kind, error, _):
        _one.release()
        phone.busy(None)
        if isinstance(error, (net.NetError, content.InstallError)):
            raise phone.Problem(_plain(error)) from error
        if isinstance(error, OSError) and error.errno == 28:
            raise phone.Problem("The phone's storage is full. Make some room, then try again.") from error


def _net(f, *args, **kw):
    try:
        return f(*args, **kw)
    except (net.NetError, content.InstallError) as e:
        raise phone.Problem(_plain(e)) from e


def _pack(id):
    if "/" in id or id.startswith("."):
        raise phone.Problem("That pack doesn't exist.")
    pack = instances.load(os.path.join(HOME, "instances", id))
    if not pack:
        raise phone.Problem("That pack doesn't exist anymore.")
    return pack


# ---- the game (Amethyst) ----

class _Pretend:
    """On a computer there's no game: enough to try the screens."""
    who, alive = [], False

    def accounts(self):
        return json.dumps(self.who)

    def signIn(self):
        self.who = [{"name": "Alex", "uuid": "", "current": True}]
        phone.emit("account", {"name": "Alex"})

    def signOut(self, name):
        self.who = [a for a in self.who if a["name"] != name]

    def choose(self, name):
        pass

    def fresh(self):
        return ""

    def running(self):
        return self.alive

    def show(self):
        pass

    def ended(self, since):
        return "crash" if os.path.exists(EXIT) else ""

    def memory(self):
        return json.dumps({"whole": 7600, "auto": 2048})

    def play(self, a):
        for i in range(5):
            phone.emit("work", {"text": "Downloading Minecraft", "part": i / 5})
            time.sleep(0.2)

    def installer(self, jar, args, java):
        pass


def _start_game():
    if not phone.android():
        return _Pretend()
    from java import jclass
    return jclass("org.mcos.launcher.Game").INSTANCE


game = _start_game()


def accounts():
    return json.loads(str(game.accounts()))


def sign_in():
    game.signIn()


def sign_out(name):
    game.signOut(name)
    return accounts()


def choose_account(name):
    game.choose(name)
    return accounts()


def back_to_game():
    game.show()


# ---- the packs ----

def _short(pack):
    return {"id": pack.id, "name": pack.name, "about": pack.describe(), "kind": pack.kind,
            "icon": bool(pack.icon_path()), "mods": len(pack.content("mods")) if pack.loader else 0,
            "played": pack.data.get("lastPlayed")}


def home():
    ended = _after()
    return {"accounts": accounts(), "packs": [_short(p) for p in instances.all_packs()], "ended": ended,
            "running": (net.read_json(PLAYING) or {}).get("pack") if game.running() else None}


def serve(path, query):
    if path.startswith("icon/"):
        icon = _pack(path[5:]).icon_path()
        return ("image/png", icon) if icon else None
    return None


def pack(id):
    p = _pack(id)
    memory = json.loads(str(game.memory()))
    out = _short(p)
    out.update({"minecraft": p.minecraft, "loader": p.loader, "memory": p.memory or 0, "phone": memory, "vulkan": bool(p.data.get("vulkan")),
                "description": p.data.get("description") or "", "worlds": [w for w, _ in p.worlds()],
                "touch": TOUCH in p.project_ids("mods"),
                "content": {k: [{"file": m["file"], "name": m["name"], "on": not m["disabled"], "version": m.get("version") or "",
                                 "source": m.get("source") or ""} for m in p.content(k)] for k in KINDS}})
    return out


def set_on(id, kind, file, on):
    _pack(id).set_disabled(kind, file, not on)


def take_out(id, kind, file):
    _pack(id).delete_file(kind, file)


def rename(id, name):
    name = name.strip()
    if not name:
        raise phone.Problem("Type a name first.")
    _pack(id).set(name=name)


def set_memory(id, memory):
    _pack(id).set(memory=memory or None)


def set_vulkan(id, vulkan):
    """Draws through the phone's Vulkan driver (ANGLE), for phones whose OpenGL ES driver gets Minecraft wrong."""
    _pack(id).set(vulkan=vulkan or None)


def delete(id):
    instances.delete(_pack(id))


# ---- new packs ----

def shelf():
    """The MC OS packs."""
    data = content.mcos_pack_list()
    return [{"id": p["id"], "name": p["name"], "about": p.get("description", "")} for p in
            sorted(data["packs"], key=lambda p: p.get("priority", 9)) if p["loader"] in instances.LOADER_NAMES]


def _for_phones(mods):
    return [m for m in mods if m["id"] not in NOT_ON_PHONES]


def _touch(p):
    """Adds the touch controls, where there are any for this pack."""
    if not p.loader or TOUCH in p.project_ids("mods"):
        return
    _tell("Adding touch controls…")
    try:
        content.install_modrinth(p, TOUCH, "mods", title="TouchController")
    except (content.InstallError, net.NetError):
        pass        # (the game's own buttons on the screen are used then)


def make_mcos(id):
    with _Work():
        data = content.mcos_pack_list()
        entry = next((p for p in data["packs"] if p["id"] == id), None)
        if not entry:
            raise phone.Problem("That pack isn't offered anymore.")
        entry = dict(entry, mods=_for_phones(entry.get("mods", [])))
        p = content.install_mcos_pack(entry, _for_phones(data.get("defaults", [])), status=_tell)
        _touch(p)
        return p.id


def make_modrinth(project, title):
    with _Work():
        _tell(f"Getting {title}…")
        info = modrinth.project(project)
        found = [v for v in modrinth.versions(project) if modrinth.primary_file(v)]
        if not found:
            raise phone.Problem(f"{title} has nothing to download.")
        v = next((v for v in found if v.get("version_type") == "release"), found[0])
        p = content.install_mrpack(v, info, _tell)
        _touch(p)
        return p.id


def make_file(path):
    with _Work():
        _tell("Opening the modpack…")
        p = content.install_mrpack_file(path, _tell)
        _touch(p)
        os.remove(path)
        return p.id


def make_custom(name, minecraft, loader):
    with _Work():
        p = content.install_custom(name.strip() or f"Minecraft {minecraft}", minecraft, loader or None, status=_tell)
        _touch(p)
        return p.id


def minecraft_versions():
    return _net(versions.releases)


def loaders(minecraft):
    """The mod loaders there are for this Minecraft."""
    with ThreadPoolExecutor(4) as pool:
        can = list(pool.map(lambda l: versions.loader_supports(l, minecraft), versions.LOADERS))
    return [l for l, yes in zip(versions.LOADERS, can) if yes]


# ---- mods, resource packs, shaders ----

def find(kind, text, id=None, source="modrinth", offset=0):
    p = _pack(id) if id else None
    if source == "mcos":
        have = p.project_ids("mods")
        return {"more": False, "found": [{"id": m["repo"], "title": m["name"], "about": m["description"], "icon": m["icon"], "have": m["repo"] in have}
                                         for m in _net(mcos_mods.mods_for, p.minecraft, p.loader, text)]}
    hits, total = _net(modrinth.search, text, kind, p.minecraft if p else None, p.loader if p and kind == "mods" else None, offset)
    have = p.project_ids(kind) if p else set()
    return {"more": offset + len(hits) < total, "found": [
        {"id": h["id"], "title": h["title"], "about": h["description"], "icon": h["icon"], "downloads": h["downloads"],
         "author": h["author"], "have": h["id"] in have} for h in hits]}


def put_in(id, kind, project, title, source="modrinth"):
    with _Work():
        p = _pack(id)
        _tell(f"Downloading {title}…")
        if source == "mcos":
            mod = next((m for m in mcos_mods.all_mods() if m["repo"] == project), None)
            if not mod:
                raise phone.Problem(f"{title} isn't offered anymore.")
            added = content.install_mcos(p, mod, _tell)
        else:
            added = content.install_modrinth(p, project, kind, _tell, title=title)
        if kind == "shaderpack":
            added += content.ensure_iris(p, _tell)
        return added


def add_file(id, kind, path):
    if not path.lower().endswith(".jar" if kind == "mods" else ".zip"):
        raise phone.Problem("Mods are .jar files." if kind == "mods" else "Resource packs and shaders are .zip files.")
    content.add_local_file(_pack(id), path, kind)
    os.remove(path)


def update(id):
    """Newer versions of the pack's mods, for the same Minecraft."""
    with _Work():
        p = _pack(id)
        _tell("Looking for updates…")
        plan = updater.Updater(lambda *_: None).plan(p, allow_new_minecraft=False)
        done = []
        for i, (item, v) in enumerate(plan["updates"]):
            _tell(f"Updating {item['name']}… ({i}/{len(plan['updates'])})")
            off = item["disabled"]
            done += content.install_modrinth(p, item.get("projectId") or v["project_id"], "mods", title=item["name"], version=v)[:1]
            new = net.safe_name(modrinth.primary_file(v)["filename"])
            if new != item["file"]:
                p.delete_file("mods", item["file"])
            p.set_disabled("mods", new, off)
        if plan["keybinds"]:
            content.ensure_keybinds(p, _tell)
            done.append("shared keybinds")
        return done


# ---- playing ----

def _loader_json(p):
    """The game version with the pack's mod loader, as the game's own launcher names it; None: not there yet."""
    folder = os.path.join(GAME, "versions")
    key = "forge" if p.loader == "neoforge" and p.minecraft == "1.20.1" else p.loader
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        v = net.read_json(os.path.join(folder, name, name + ".json")) or {}
        if v.get("inheritsFrom") == p.minecraft and p.loader_version in name and key in name.lower():
            if p.loader == "forge" and "neoforge" in name.lower():
                continue
            return name
    return None


def _get_loader(p):
    """Puts Fabric or Quilt in; Forge and NeoForge have an installer that runs in its own window."""
    base = {"fabric": versions.FABRIC, "quilt": versions.QUILT}.get(p.loader)
    if base:
        v = net.get_json(f"{base}/versions/loader/{p.minecraft}/{p.loader_version}/profile/json")
        net.write_json(os.path.join(GAME, "versions", v["id"], v["id"] + ".json"), v)
        return v["id"]
    if p.loader == "neoforge":
        name = "forge" if p.minecraft == "1.20.1" else "neoforge"
        full = f"{p.minecraft}-{p.loader_version}" if name == "forge" and "-" not in p.loader_version else p.loader_version
        url = f"https://maven.neoforged.net/releases/net/neoforged/{name}/{full}/{name}-{full}-installer.jar"
        args = "-jar {jar} --install-client"
    else:
        full = f"{p.minecraft}-{p.loader_version}"
        url = f"https://maven.minecraftforge.net/net/minecraftforge/forge/{full}/forge-{full}-installer.jar"
        args = "-javaagent:{agent}=\"{id}\" -jar {jar}".replace("{id}", f"{p.minecraft}-forge-{p.loader_version}")
    jar = os.path.join(phone.cache, "loader-installer.jar")
    net.download(url, jar)
    game.installer(jar, args, _java_for(p.minecraft))
    return None


def _java_for(mc):
    key = versions.version_key(mc)
    return 25 if key >= [26] else 21 if key >= [1, 20, 5] else 17 if key >= [1, 17] else 8


def play(id, again=False):
    """Starts the pack. {"wait": true}: the mod loader's installer is open, play again when it's done."""
    with _Work():
        p = _pack(id)
        if game.running():
            raise phone.Problem("Minecraft is still open. Go back to it, or close it first.")
        who = accounts()
        if not who:
            raise phone.Problem("Sign in with your Microsoft account first.")
        _tell("Checking your account…")
        wrong = str(game.fresh() or "")
        if wrong:
            raise phone.Problem(wrong)
        version = p.minecraft
        if p.loader:
            version = _loader_json(p)
            if not version:
                if again:
                    raise phone.Problem(f"{instances.LOADER_NAMES[p.loader]} wasn't put in completely. Try again.")
                _tell(f"Getting {instances.LOADER_NAMES[p.loader]}…")
                version = _get_loader(p)
                if not version:
                    return {"wait": True}
        shared.link_folders(p)
        shared.keybinds_in(p)
        shared.resource_packs_on(p)
        touch = any(m.get("projectId") == TOUCH and not m["disabled"] for m in p.content("mods"))
        if os.path.exists(EXIT):
            os.remove(EXIT)
        net.write_json(PLAYING, {"pack": p.id, "started": time.time()})
        try:
            game.play(json.dumps({"version": version, "java": _java_for(p.minecraft), "folder": f"instances/{p.id}", "name": p.name,
                                  "memory": p.memory or 0, "vulkan": bool(p.data.get("vulkan")), "controls": _controls() if touch else ""}))
        except Exception as e:
            os.remove(PLAYING)
            said = re.sub(r"^[\w.]+(?:Exception|Error): ", "", str(e))
            raise phone.Problem(_plain(f"Minecraft couldn't be downloaded. {said}")) from e
        p.played(0)
        return {}


def _controls():
    """The buttons over the game when TouchController handles walking and tapping: only the menu ones."""
    folder = os.path.join(HOME, "controlmap")
    whole = net.read_json(os.path.join(folder, "default.json"))
    if not whole:
        return ""
    keep = []
    for b in whole.get("mControlDataList", []):
        if (b.get("keycodes") or [0])[0] not in (-9, -2):       # (its own menu, hide the buttons)
            if not b.get("displayInMenu", True):
                continue
            b["displayInGame"] = False
        keep.append(b)
    whole["mControlDataList"], whole["mJoystickDataList"] = keep, []
    net.write_json(os.path.join(folder, "mcos-touch.json"), whole)
    return "mcos-touch.json"


def _after():
    """Once after the game was closed: keeps its settings for every pack, puts screenshots with the phone's
    pictures, and finds out why it crashed. {"pack", "name", "problems": [...]} or None."""
    now = net.read_json(PLAYING)
    if not now or game.running() or _one.locked():
        return None
    os.remove(PLAYING)
    try:
        p = _pack(now["pack"])
    except phone.Problem:
        return None
    started = now["started"]
    why = str(game.ended(int(started * 1000)) or "")
    gone = net.read_json(EXIT)
    if gone:
        os.remove(EXIT)
    p.played(max(0, _last_write(p, started) - started))
    shared.keybinds_out(p)
    threading.Thread(target=_pictures, daemon=True).start()
    if why == "memory":
        return {"pack": p.id, "name": p.name, "problems": [{
            "kind": "phone_memory", "title": "The phone ran out of memory, so Android closed Minecraft.",
            "about": "Close other apps before you play. Fewer mods and a shorter render distance help too."}]}
    if not gone and why != "crash":
        return None
    logs = crash.collect_logs(p, started)
    logs["prism"] = crash._read(os.path.join(HOME, "latestlog.txt"), tail=200_000)
    found = crash.diagnose(p, logs, did_not_start=not logs.get("latest"))
    found = found or [crash.Problem("unknown")]
    out = []
    for x in found[:3]:
        kind = "unknown" if x.kind == "prism_stopped" else x.kind
        out.append({"kind": kind, "title": _plain(x.title()), "about": _plain(x.explanation()) if kind != "unknown" else "No known cause was found. If it keeps happening, choose the other Graphics in the pack.",
                    "log": x.log or crash.error_lines(logs) or (logs["prism"] or "")[-1500:], "mod": x.mod, "mod_name": x.mod_name or x.mod, "other": x.other,
                    "java": x.java, "file": x.file, "version_needed": x.version_needed, "other_name": x.other_name,
                    "fix": kind in ("missing_mod", "other_version", "incompatible", "out_of_memory", "too_much_memory"),
                    "off": bool(x.mod and crash.jar_of(p, x.mod))})
    return {"pack": p.id, "name": p.name, "problems": out}


def _last_write(p, or_):
    try:
        return os.path.getmtime(os.path.join(p.folder, "logs", "latest.log"))
    except OSError:
        return or_


def fix(id, problem):
    """Does what's safe about a crash; a sentence about it, or a Problem."""
    with _Work():
        p = _pack(id)
        _tell("Fixing it…")
        x = crash.Problem(problem["kind"], problem.get("mod"), problem.get("mod_name"),
                          **{k: problem.get(k) for k in ("other", "other_name", "version_needed", "java", "file")})
        said = crash.automatic_fix(p, x, _tell)
        if not said:
            raise phone.Problem("That couldn't be fixed by itself. Turning the mod off helps most of the time.")
        return said


def turn_off(id, mod):
    p = _pack(id)
    off = [n for i, n in crash.needs_it(p, mod) if crash.turn_off(p, i)]
    return [n for n in [crash.turn_off(p, mod), *off] if n]


def _pictures():
    """New screenshots go to the phone's own pictures."""
    folder = os.path.join(shared.screenshots_dir())
    seen_file = os.path.join(HOME, "shared", "pictures-saved.json")
    seen = net.read_json(seen_file, [])
    try:
        names = sorted(n for n in os.listdir(folder) if n.lower().endswith(".png") and n not in seen)
    except OSError:
        return
    for n in names:
        try:
            phone.save(os.path.join(folder, n), n, "image/png", move=False)
        except Exception:  # noqa: BLE001 (tried again after the next game)
            continue
        seen.append(n)
        net.write_json(seen_file, seen)


shared.screenshots_dir = lambda: os.path.join(HOME, "shared", "screenshots")
