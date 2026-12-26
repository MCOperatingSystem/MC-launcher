"""Starts Minecraft through the Prism Launcher this launcher brings along, for real: Prism out of
sight, a pack linked into it, and the game found again by the launcher. For the Windows and Mac
versions (CI). A computer without a graphics card stops at "no OpenGL", which is far enough.

  JAVA_HOME=… (Java 21) MCOS_PRISM_COMMAND=…/prismlauncher python tests/e2e_prism.py"""

import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

home = tempfile.mkdtemp()
os.environ.update(MCOS_LAUNCHER_HOME=os.path.join(home, "launcher"), APPDATA=os.path.join(home, "appdata"),
                  XDG_DATA_HOME=os.path.join(home, "data"))

import urllib.request  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402

from mcos_launcher import osdep, procs, updater  # noqa: E402
from mcos_launcher.prism import Launch, Prism  # noqa: E402

META = "https://meta.prismlauncher.org/v1/"


def fetch(url, *path):
    """A download, saved in Prism's folder where Prism itself would put it."""
    request = urllib.request.Request(url, headers={"User-Agent": "MCOS-launcher-test"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=60) as r:
                data = r.read()
            break
        except OSError:
            if attempt == 3:
                raise
            time.sleep(3)
    target = os.path.join(prism.data_dir, *path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as f:
        f.write(data)
    return data


def jar(library):
    """(address, folders and name) of a library, from its name: group:thing:version:kind."""
    group, thing, version, *kind = library["name"].split(":")
    path = [*group.split("."), thing, version, "-".join([thing, version, *kind]) + ".jar"]
    found = library.get("downloads", {}).get("artifact", {}).get("url")
    return found or (library.get("url") or "https://libraries.minecraft.net/").rstrip("/") + "/" + "/".join(path), path


def get_game(minecraft, loader):
    """Without a real account Prism only plays what's already here, so this gets Minecraft first."""
    fetch(META + "index.json", "meta", "index.json")
    parts, libraries = [("net.minecraft", minecraft), ("net.fabricmc.intermediary", minecraft),
                        ("net.fabricmc.fabric-loader", loader)], []
    for uid, version in parts:   # (grows: Minecraft names the LWJGL it needs)
        fetch(f"{META}{uid}/index.json", "meta", uid, "index.json")
        info = json.loads(fetch(f"{META}{uid}/{version}.json", "meta", uid, version + ".json"))
        libraries += info.get("libraries", []) + ([info["mainJar"]] if "mainJar" in info else [])
        parts += [(r["uid"], r["suggests"]) for r in info.get("requires", []) if r["uid"] == "org.lwjgl3"]
        if "assetIndex" in info:
            index = info["assetIndex"]
            objects = json.loads(fetch(index["url"], "assets", "indexes", index["id"] + ".json"))["objects"]
            for name in objects:
                if name.startswith("icons/"):
                    h = objects[name]["hash"]
                    fetch(f"https://resources.download.minecraft.net/{h[:2]}/{h}", "assets", "objects", h[:2], h)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda library: fetch(jar(library)[0], "libraries", *jar(library)[1]), libraries))


osdep.app_data = lambda: os.path.join(home, "appdata")
prism = Prism.find()
assert prism, "no Prism Launcher"
os.makedirs(prism.data_dir)
now = int(time.time())
later = now + 30 * 24 * 3600
# somebody who owns the game, without a real sign-in (Prism's offline account plays)
with open(os.path.join(prism.data_dir, "accounts.json"), "w") as f:
    json.dump({"formatVersion": 3, "accounts": [{
        "type": "MSA", "active": True, "msa-client-id": "c36a9fb6-4f2a-41ff-90bd-ae7cc92031eb",
        "entitlement": {"canPlayMinecraft": True, "ownsMinecraft": True},
        "profile": {"id": "0" * 31 + "1", "name": "Tester", "capes": [], "skin": {"id": "", "url": "", "variant": ""}},
        "msa": {"token": "x", "refresh_token": "x", "exp": later, "iat": now},
        "utoken": {"token": "x", "exp": later, "iat": now, "extra": {"uhs": "x"}},
        "xrp-mc": {"token": "x", "exp": later, "iat": now, "extra": {"uhs": "x"}},
        "ygg": {"token": "x", "exp": later, "iat": now}}, {
        "type": "Offline", "active": False, "entitlement": {"canPlayMinecraft": True, "ownsMinecraft": True},
        "profile": {"id": "0" * 31 + "2", "name": "Offline", "capes": [], "skin": {"id": "", "url": "", "variant": ""}},
        "ygg": {"token": "0", "iat": now, "extra": {"clientToken": "0", "userName": "Offline"}}}]}, f)
prism.prepare()
assert prism.playable_account(), "the account isn't seen"
game = os.path.join(home, "launcher", "instances", "A pack é")
os.makedirs(game)
spec = {"name": "A pack é", "minecraft": "1.21.8", "loader": "fabric", "loader_version": "0.17.3", "game_dir": game,
        "memory": 1024, "account": "0" * 31 + "2",
        "java": os.path.join(os.environ["JAVA_HOME"], "bin", "javaw.exe" if osdep.WINDOWS else "java")}
get_game(spec["minecraft"], spec["loader_version"])
iid = prism.write_instance(spec)
launch = Launch(prism, iid, game, ["--launch", iid, "--offline", "Tester"], None)
end = launch.wait_for_game(status=print, question=lambda: print("Prism asks something"))
print("result:", end, launch.detail)
latest = os.path.join(game, "logs", "latest.log")
until = time.time() + 180
text = ""
while end == "started" and time.time() < until and "Setting user" not in text and "GLFW" not in text \
        and "OpenGL" not in text:
    time.sleep(1)
    if os.path.exists(latest):
        with open(latest, encoding="utf-8", errors="replace") as f:
            text = f.read()
pid = prism.game_pid(iid, game)
print("game process:", pid, procs.running_in(game))
print(text[:2500])
launch.stop()
time.sleep(3)
if end != "started":
    with open(prism.log_file(), encoding="utf-8", errors="replace") as f:
        print(f.read()[-6000:])
assert end == "started", end
assert "Minecraft" in text, "the game's log isn't in the pack's folder"
assert prism.game_pid(iid, game) is None, "the game is still running"
prism.remove_instance(game)
assert os.path.isdir(game) and os.path.exists(latest), "removing Prism's copy took the pack along"
print("ok", updater.launcher_open())
