# SPDX-License-Identifier: GPL-3.0-or-later
"""The Minecraft updater (MC OS runs it at every login: mcos-minecraft-updater).

For every pack with automatic updates: newer mod files from Modrinth, the shared keybind mods, and
for packs made here a move to a newer Minecraft once every mod is out for it. Updates are tried
first in a copy of the pack, started offline through Prism on a virtual screen; they're only put
in if the game reaches the title screen (and the last world) without crashing. Tested updates
wait in minecraft-updater/pending/ until the pack isn't being played and the launcher is closed."""

import datetime
import os
import re
import shutil
import subprocess
import sys
import time

from . import content, instances, keybinds, modrinth, net, osdep, paths, procs, versions
from .prism import CRASHED, Prism

MAX_NEWER = 8
BACKUPS_KEPT = 3
MAX_WORLD = 2 * 1024 ** 3
NOT_COPIED = {"saves", "logs", "crash-reports", "screenshots", "flashback", "backups", ".cache", "debug", "natives", "bin",
              ".fabric", "mcos-icon.png"}
TITLE_SCREEN = re.compile(r"Sound engine started|OpenAL initialized|Created: \d+x\d+x\d+ minecraft:textures/atlas/")
IN_WORLD = re.compile(r"joined the game")
SHARED = ("libraries", "assets", "meta", "java", "cache", "translations", "themes", "iconthemes", "icons", "catpacks")


def loaders_for(kind, loader):
    if kind == "mods":
        return modrinth.mod_loaders(loader) or None
    if kind == "resourcepack":
        return ["minecraft"]
    if kind == "shaderpack":
        return ["iris"]
    return None


def launcher_open():
    pid = net.read_json(os.path.join(paths.root(), "launcher.pid"), {}).get("pid")
    return bool(pid) and procs.alive(int(pid)) and "mcos" in " ".join(procs.cmdline(int(pid))).lower()


class Updater:
    def __init__(self, out=print):
        self.out = out
        self.home = paths.updater_home()
        self.summary = []
        os.makedirs(self.home, exist_ok=True)

    # ---- planning ----

    def items(self, pack):
        out = []
        # resource packs and shaders are shared by every pack, so no one pack's update may swap them
        for kind in ("mods",):
            for m in pack.content(kind):
                m["sha1"] = net.file_hash(m["path"])
                out.append(m)
        return out

    def plan(self, pack, allow_new_minecraft=True, kb=None):
        """{target, updates:[(item, version)], additions:[version], blockers:[...]}"""
        plan = {"target": pack.minecraft, "updates": [], "additions": [], "blockers": [], "keybinds": []}
        kb = keybinds.builds() if kb is None else kb
        use_kb = bool(kb) and pack.loader in ("fabric", "quilt")
        groups, kb_items = {}, []
        for item in self.items(pack):
            if use_kb and item["type"] == "mods" and keybinds.mod_of(item["file"]):
                kb_items.append(item)
                continue
            loaders = loaders_for(item["type"], pack.loader)
            if not loaders:
                plan["blockers"].append(item["file"])
                continue
            groups.setdefault(tuple(loaders), []).append(item)

        def lookup(mc):
            found = {}
            for loaders, items in groups.items():
                found.update(modrinth.updates([i["sha1"] for i in items], list(loaders), mc))
            return found

        count = len({i["sha1"] for items in groups.values() for i in items})
        can_move = (allow_new_minecraft and pack.follows_minecraft and pack.loader in (None, "fabric")
                    and not plan["blockers"])
        if can_move:
            releases = modrinth.game_versions()
            if pack.minecraft in releases:
                # newest first: the biggest step every mod is ready for
                for candidate in releases[:releases.index(pack.minecraft)][:MAX_NEWER]:
                    if pack.loader == "fabric" and not versions.loader_supports("fabric", candidate):
                        continue
                    if use_kb and not keybinds.find(candidate, pack.loader, kb):
                        continue
                    found = lookup(candidate)
                    if len(found) == count:
                        plan["target"] = candidate
                        for items in groups.values():
                            for i in items:
                                v = found[i["sha1"]]
                                if modrinth.primary_file(v)["hashes"]["sha1"].lower() != i["sha1"].lower():
                                    plan["updates"].append((i, v))
                        self._finish(pack, plan, found, kb_items, kb)
                        return plan
        found = lookup(pack.minecraft)
        for items in groups.values():
            for i in items:
                v = found.get(i["sha1"])
                if v and modrinth.primary_file(v)["hashes"]["sha1"].lower() != i["sha1"].lower():
                    plan["updates"].append((i, v))
        self._finish(pack, plan, found, kb_items, kb)
        return plan

    def _finish(self, pack, plan, found, kb_items, kb):
        loaders = modrinth.mod_loaders(pack.loader)
        if not pack.loader:
            return
        present = {v.get("project_id") for v in found.values()}
        present |= {i.get("projectId") for i in self.items(pack) if i.get("projectId")}
        if content.QUILTED_FABRIC_API in present:
            present.add(content.FABRIC_API)
        required = []
        for _, v in plan["updates"]:
            required += modrinth.required_projects(v)
        build = keybinds.find(plan["target"], pack.loader, kb) if kb else None
        if build:
            have = {keybinds.mod_of(i["file"]): i for i in kb_items}
            for f in build["files"]:
                mod = keybinds.mod_of(f["name"])
                if mod not in have or have[mod]["file"] != f["name"]:
                    plan["keybinds"].append((have.get(mod), f, build.get("version")))
            required += build.get("modrinth_requires", [])
        todo, lookups = list(dict.fromkeys(required)), 0
        while todo and lookups < 20:
            pid = todo.pop(0)
            if pid in present:
                continue
            lookups += 1
            present.add(pid)
            v = modrinth.best_version(pid, loaders, plan["target"], allow_beta=False)
            if not v:
                plan["blockers"].append(f"a needed mod ({pid}) has no version for Minecraft {plan['target']}")
                continue
            plan["additions"].append(v)
            todo += modrinth.required_projects(v)

    @staticmethod
    def has_updates(plan):
        return bool(plan["updates"] or plan["additions"] or plan["keybinds"])

    # ---- checking ----

    def check(self):
        lock = open(os.path.join(self.home, "lock"), "w")
        try:
            osdep.lock(lock)
        except OSError:
            self.out("The Minecraft updater is already running")
            return 0
        self.apply_pending(locked=True)
        kb = keybinds.builds()
        prism = Prism.find()
        failed = 0
        for pack in instances.all_packs():
            if not pack.auto_update:
                self.out(f"{pack.name}: automatic updates are off")
                continue
            if os.path.isfile(os.path.join(self.pending_dir(pack), "plan.json")):
                self.out(f"{pack.name}: tested updates are already waiting")
                continue
            try:
                self.check_pack(pack, prism, kb)
            except Exception as e:  # one pack mustn't stop the others
                failed += 1
                self.out(f"{pack.name}: couldn't be checked: {e}")
        self.apply_pending(locked=True)
        return failed

    def check_pack(self, pack, prism, kb):
        self.out(f"## Checking {pack.name}")
        plan = self.plan(pack, kb=kb)
        for b in plan["blockers"]:
            self.out(f"  note: {b}")
        if not self.has_updates(plan):
            self.out(f"{pack.name} is up to date")
            return
        result, detail = self.stage_and_test(pack, plan, prism)
        if result == "crashed" and plan["target"] != pack.minecraft:
            self.summary.append(f"{pack.name}: Minecraft {plan['target']} crashed with its mods; "
                                f"staying on {pack.minecraft}")
            plan = self.plan(pack, allow_new_minecraft=False, kb=kb)
            if not self.has_updates(plan):
                return
            result, detail = self.stage_and_test(pack, plan, prism)
        if result == "crashed":
            self.summary.append(f"{pack.name}: updates held back, the game crashed with them ({detail})")
        elif result == "not tested":
            self.out(f"{pack.name}: updates not tested, so not put in: {detail}")

    def pending_dir(self, pack):
        return os.path.join(self.home, "pending", pack.id)

    def stage_and_test(self, pack, plan, prism):
        pending = self.pending_dir(pack)
        files = os.path.join(pending, "files")
        staging = os.path.join(self.home, "staging", pack.id)
        net.rmtree(pending)
        net.rmtree(staging)
        os.makedirs(files)
        record = {"folder": pack.folder, "name": pack.name, "from": pack.minecraft, "to": plan["target"],
                  "base": {f"{i['type']}/{i['file']}": i["sha1"] for i in self.items(pack)}, "changes": []}
        try:
            for item, v in plan["updates"]:
                f = modrinth.primary_file(v)
                self._download(f["url"], files, f["filename"], f["hashes"].get("sha1"), f["hashes"].get("sha512"))
                record["changes"].append({"type": item["type"], "old": item["file"], "new": f["filename"],
                                          "disabled": item["disabled"], "projectId": v["project_id"],
                                          "versionId": v["id"], "version": v.get("version_number"),
                                          "name": item.get("name")})
            for v in plan["additions"]:
                f = modrinth.primary_file(v)
                self._download(f["url"], files, f["filename"], f["hashes"].get("sha1"), f["hashes"].get("sha512"))
                record["changes"].append({"type": "mods", "old": None, "new": f["filename"], "disabled": False,
                                          "projectId": v["project_id"], "versionId": v["id"],
                                          "version": v.get("version_number")})
            for old, f, version in plan["keybinds"]:
                self._download(f["url"], files, f["name"], f.get("sha1"), f.get("sha512"))
                record["changes"].append({"type": "mods", "old": old["file"] if old else None, "new": f["name"],
                                          "disabled": False, "projectId": "MCOperatingSystem/multi-keybinds",
                                          "source": "mcos", "version": version,
                                          "name": instances.pretty_name(f["name"]).title()})
            loader_version = pack.loader_version
            if plan["target"] != pack.minecraft and pack.loader == "fabric":
                loader_version = versions.best_loader_version("fabric", plan["target"])
                record["loaderVersion"] = loader_version
            copy_pack(pack.folder, staging)
            for c in record["changes"]:
                folder = os.path.join(staging, instances.CONTENT_FOLDERS[c["type"]])
                os.makedirs(folder, exist_ok=True)
                if c["old"]:
                    for name in (c["old"], c["old"] + ".disabled"):
                        try:
                            os.unlink(os.path.join(folder, name))
                        except OSError:
                            pass
                shutil.copy2(os.path.join(files, c["new"]), os.path.join(folder, c["new"]))
            world = copy_newest_world(pack.folder, staging, plan["target"])
            spec = dict(pack.spec(), minecraft=plan["target"], loader_version=loader_version, game_dir=staging)
            result, detail = SmokeTest(prism, os.path.join(self.home, "prism-test"), self.out).run(spec, world)
            self.out(f"  test: {result}: {detail}")
            if result == "works":
                record["tested"] = detail
                net.write_json(os.path.join(pending, "plan.json"), record)
            else:
                net.rmtree(pending)
            return result, detail
        except BaseException:
            net.rmtree(pending)
            raise
        finally:
            net.rmtree(staging)

    def _download(self, url, folder, name, sha1, sha512):
        if not sha1 and not sha512:
            raise net.NetError(f"{name} has no checksum to check it against")
        net.download(url, os.path.join(folder, net.safe_name(name)), sha1=sha1, sha512=sha512)

    # ---- putting tested updates in ----

    def apply_pending(self, locked=False, launcher_starting=False):
        root = os.path.join(self.home, "pending")
        if not os.path.isdir(root):
            return
        if not launcher_starting and launcher_open():
            self.out("The launcher is open, so tested updates wait until it's closed")
            return
        lock = None
        if not locked:
            lock = open(os.path.join(self.home, "lock"), "w")
            try:
                osdep.lock(lock)
            except OSError:
                return  # a check is running; it puts them in itself
        for name in os.listdir(root):
            folder = os.path.join(root, name)
            record = net.read_json(os.path.join(folder, "plan.json"))
            if not isinstance(record, dict):
                net.rmtree(folder)
                continue
            try:
                self.apply_one(folder, record)
            except Exception as e:
                self.out(f"{record.get('name')}: couldn't put the updates in: {e}")

    def apply_one(self, folder, record):
        pack = instances.load(record["folder"])
        if not pack:
            net.rmtree(folder)
            return
        now = {f"{i['type']}/{i['file']}": i["sha1"] for i in self.items(pack)}
        if now != record["base"] or pack.minecraft != record["from"]:
            self.out(f"{pack.name}: changed since the updates were tested; they'll be tested again")
            net.rmtree(folder)
            return
        if procs.running_in(pack.folder):
            self.out(f"{pack.name} is being played; its updates go in next time")
            return
        self.out(f"## Updating {pack.name}")
        backup = os.path.join(self.home, "backups", pack.id, datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S"))
        os.makedirs(backup, exist_ok=True)
        shutil.copy2(os.path.join(pack.folder, instances.FILE), backup)
        for c in record["changes"]:
            dest = os.path.join(pack.folder, instances.CONTENT_FOLDERS[c["type"]])
            os.makedirs(dest, exist_ok=True)
            if c["old"]:
                for name in (c["old"], c["old"] + ".disabled"):
                    if os.path.exists(os.path.join(dest, name)):
                        shutil.move(os.path.join(dest, name), os.path.join(backup, name))
            target = c["new"] + (".disabled" if c.get("disabled") else "")
            shutil.move(os.path.join(folder, "files", c["new"]), os.path.join(dest, target))
            info = {k: c.get(k) for k in ("projectId", "versionId", "version", "name")}
            info["source"] = c.get("source", "modrinth")
            if c["old"]:
                pack.replace_file(c["type"], c["old"], c["new"], **info)
            else:
                info["name"] = info["name"] or instances.pretty_name(c["new"])
                pack.remember(c["type"], c["new"], **info)
        if record["to"] != record["from"]:
            pack.set(minecraft=record["to"], loaderVersion=record.get("loaderVersion") or pack.loader_version)
            self.out(f"{pack.name} moved to Minecraft {record['to']}")
        net.rmtree(folder)
        n = len(record["changes"])
        self.summary.append(f"{pack.name}" + ("" if record["to"] == record["from"]
                                               else f" moved to Minecraft {record['to']},")
                            + f" {n} file{'s' if n != 1 else ''} updated, tested: {record.get('tested')}")
        sync_one(pack)
        backups = sorted(os.listdir(os.path.dirname(backup)))
        for old in backups[:-BACKUPS_KEPT]:
            net.rmtree(os.path.join(os.path.dirname(backup), old))


def sync_one(pack):
    prism = Prism.find()
    if prism and os.path.isdir(os.path.join(prism.instances_dir(), prism.instance_id(pack.folder))):
        try:
            prism.write_instance(pack.spec())
        except Exception:
            pass


def copy_pack(src, dest):
    """A copy for the test; jars and zips the game only reads are hard links."""
    for dirpath, dirnames, filenames in os.walk(src):
        rel = os.path.relpath(dirpath, src)
        if rel == ".":
            dirnames[:] = [d for d in dirnames if d not in NOT_COPIED]
        os.makedirs(os.path.join(dest, rel), exist_ok=True)
        for name in filenames:
            if rel == "." and name in NOT_COPIED:
                continue
            s, d = os.path.join(dirpath, name), os.path.join(dest, rel, name)
            if name.lower().endswith((".jar", ".zip")):
                try:
                    os.link(s, d)
                    continue
                except OSError:
                    pass
            try:
                shutil.copy2(s, d)
            except OSError:
                pass


def supports_quick_play(mc):
    parts = re.split(r"[.\-]", mc)
    try:
        major = int(parts[0])
        return major > 1 or (len(parts) > 1 and int(parts[1]) >= 20)
    except ValueError:
        return False


def copy_newest_world(src, dest, mc):
    if not supports_quick_play(mc):
        return None
    pack = instances.Pack(src, {})
    worlds = pack.worlds()
    if not worlds:
        return None
    name = worlds[0][0]
    world = os.path.join(src, "saves", name)
    size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(world) for f in fs)
    if size > MAX_WORLD:
        return None
    shutil.copytree(world, os.path.join(dest, "saves", name), ignore=shutil.ignore_patterns("session.lock"),
                    dirs_exist_ok=True)
    return name


class SmokeTest:
    """Starts a copy of a pack offline through Prism (its own data folder) on a virtual screen."""

    PLAYER = "MCOSTest"
    TITLE_TIMEOUT = 25 * 60
    WORLD_TIMEOUT = 6 * 60
    SETTLE = 30

    def __init__(self, prism, root, log, cancelled=None):
        self.prism, self.root, self.log = prism, root, log
        self.cancelled = cancelled or (lambda: False)

    def run(self, spec, world=None):
        if not self.prism:
            return "not tested", "Prism Launcher isn't installed"
        if not self.prism.is_set_up():
            return "not tested", "nobody has signed in to Prism Launcher yet (Microsoft account)"
        xvfb_run = shutil.which("xvfb-run") if osdep.LINUX else None
        if osdep.LINUX and not xvfb_run:
            return "not tested", "xvfb-run isn't installed"
        iid = "mcos-test"
        try:
            self.prepare()
            spec = dict(spec, account=self.prism.playable_account()["id"], wrapper=None)
            self.prism.write_instance(spec, iid, os.path.join(self.root, "instances"))
            try:
                os.unlink(os.path.join(spec["game_dir"], "logs", "latest.log"))
            except OSError:
                pass
        except Exception as e:
            return "not tested", f"couldn't prepare the test: {e}"
        args = self.prism.command + ["--dir", self.root, "--launch", iid, "--offline", self.PLAYER]
        if world:
            args += ["--world", world]
        env = dict(os.environ)
        for k in list(env):
            if k.startswith("MCOS_REAL_") or k == "WAYLAND_DISPLAY":
                env.pop(k)
        if not osdep.LINUX:  # there the test game opens its window on the player's screen
            env = self.prism.environment()
        else:
            env.update(QT_QPA_PLATFORM="offscreen", LIBGL_ALWAYS_SOFTWARE="1",
                       __GLX_VENDOR_LIBRARY_NAME="mesa", SDL_AUDIODRIVER="dummy")
        with open(os.path.join(self.root, "prism-output.log"), "wb") as out:
            screen = [xvfb_run, "-a", "-s", "-screen 0 1280x720x24 -nolisten tcp"] if xvfb_run else []
            proc = subprocess.Popen(screen + args,
                                    env=env, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            return self.watch(proc, spec["game_dir"], world is not None)
        finally:
            if not osdep.LINUX:
                procs.stop_tree(proc.pid)
            try:
                if osdep.LINUX:
                    os.killpg(proc.pid, 15)
                proc.wait(10)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    if osdep.LINUX:
                        os.killpg(proc.pid, 9)
                except OSError:
                    pass

    def prepare(self):
        os.makedirs(self.root, exist_ok=True)
        net.rmtree(os.path.join(self.root, "instances"))
        net.rmtree(os.path.join(self.root, "logs"))
        os.makedirs(os.path.join(self.root, "instances"))
        for name in SHARED:
            target = os.path.join(self.prism.data_dir, name)
            link = os.path.join(self.root, name)
            os.makedirs(target, exist_ok=True)
            if osdep.is_link(link) or not os.path.exists(link):
                if osdep.is_link(link):
                    os.unlink(link)
                osdep.link(target, link)
        shutil.copy2(os.path.join(self.prism.data_dir, "accounts.json"), os.path.join(self.root, "accounts.json"))
        from . import ini
        lines = ini.read_lines(self.prism.cfg)
        values = {"InstanceDir": "instances", "ShowConsole": "false", "ShowConsoleOnError": "false",
                  "AutoCloseConsole": "false", "CloseAfterLaunch": "false", "QuitAfterGameStop": "true",
                  "AutomaticJavaDownload": "true", "AutomaticJavaSwitch": "true",
                  "UserAskedAboutAutomaticJavaDownload": "true", "IgnoreJavaWizard": "true",
                  "Language": ini.get(lines, "General", "Language") or "en_US",
                  "ApplicationTheme": ini.get(lines, "General", "ApplicationTheme") or "system",
                  "IconTheme": ini.get(lines, "General", "IconTheme") or "flat",
                  "EnableFeralGamemode": "false", "EnableMangoHud": "false", "UseDiscreteGpu": "false",
                  "UseZink": "false", "UseNativeGLFW": "false", "UseNativeOpenAL": "false",
                  "PreLaunchCommand": None, "PostExitCommand": None, "WrapperCommand": None,
                  "UseCommands": None}
        ini.write(os.path.join(self.root, "prismlauncher.cfg"), ini.set_values(lines, "General", values))

    def watch(self, proc, game_dir, join_world):
        latest = os.path.join(game_dir, "logs", "latest.log")
        reports = os.path.join(game_dir, "crash-reports")
        started = time.time()
        title_at = world_at = None
        given_up = False
        pos = 0
        carry = ""
        while True:
            time.sleep(2)
            now = time.time()
            if self.cancelled():
                return "cancelled", "stopped"
            try:
                crash = [f for f in os.listdir(reports) if f.endswith(".txt")]
            except OSError:
                crash = []
            if crash:
                return "crashed", f"the game crashed (crash-reports/{crash[0]})"
            try:
                with open(latest, "rb") as f:
                    if os.path.getsize(latest) < pos:
                        pos = 0
                    f.seek(pos)
                    data = f.read(8 << 20)
                    pos += len(data)
                carry += data.decode("utf-8", "replace")
            except OSError:
                pass
            if "\n" in carry:
                text, carry = carry.rsplit("\n", 1)
                for line in text.split("\n"):
                    if CRASHED.search(line):
                        return "crashed", "the game crashed: " + line.strip()[:200]
                    if title_at is None and TITLE_SCREEN.search(line):
                        title_at = now
                        self.log("  reached the title screen")
                    if world_at is None and IN_WORLD.search(line):
                        world_at = now
                        self.log("  joined the world")
            if proc.poll() is not None:
                if title_at is None and not os.path.exists(latest):
                    return "not tested", "Prism Launcher stopped before the game started"
                return "crashed", f"the game closed by itself (exit code {proc.returncode})"
            if title_at is None:
                if now - started > self.TITLE_TIMEOUT:
                    return (("crashed", "the game didn't reach the title screen") if os.path.exists(latest)
                            else ("not tested", "the game never started"))
                continue
            if join_world and world_at is None and not given_up:
                if now - title_at > self.WORLD_TIMEOUT:
                    self.log("  didn't get into the world (no crash); counting the title screen test")
                    given_up = True
                continue
            if now - (world_at or title_at) >= self.SETTLE:
                return "works", ("reached the title screen and played the world" if world_at
                                 else "reached the title screen")


# ---- what MC OS runs ----

def write_scripts():
    """The scripts MC OS's updater service and MC-OS Update run (they point at this launcher)."""
    if not osdep.LINUX:
        return
    entry = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0].endswith("mcos-launcher") else "mcos-launcher"
    entry = shutil.which("mcos-launcher") or entry
    q = "'" + entry.replace("'", "'\\''") + "'"
    run = paths.updater_script()
    os.makedirs(os.path.dirname(run), exist_ok=True)
    _write_exec(run, "#!/bin/sh\n# MC OS launcher: runs the Minecraft updater. Written by the launcher every "
                     f"time it starts.\n# usage: run check|apply|sync-prism [--once-per-boot]\nexec {q} --updater \"$@\"\n")
    providers = paths.update_providers()
    if os.path.isdir(os.path.dirname(providers)) or os.path.exists("/usr/bin/mcos-update"):
        os.makedirs(providers, exist_ok=True)
        _write_exec(os.path.join(providers, "mcos-launcher-modpacks"),
                    "#!/bin/sh\n# MC OS launcher: lets MC-OS Update count and put in pack updates.\n"
                    f"# usage: mcos-launcher-modpacks count|update\nexec {q} --updates \"$1\"\n")


def _write_exec(path, text):
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return
    except OSError:
        pass
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path + ".tmp", 0o755)
    os.replace(path + ".tmp", path)


def notify(lines):
    if lines and shutil.which("notify-send"):
        subprocess.run(["notify-send", "--app-name=Minecraft updater", "--icon=mcos-launcher",
                        "Minecraft updater", "\n".join(lines)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def logger():
    os.makedirs(paths.updater_home(), exist_ok=True)
    path = os.path.join(paths.updater_home(), "updater.log")
    try:
        os.unlink(path)
    except OSError:
        pass

    def out(line):
        print(line, flush=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {line}\n")
    return out


def main(args):
    command = args[0] if args else ""
    if command not in ("check", "apply", "sync-prism"):
        print("usage: mcos-launcher --updater check|apply|sync-prism [--once-per-boot]", file=sys.stderr)
        return 2
    from . import migrate
    migrate.run()
    out = logger()
    if command == "sync-prism":
        prism = Prism.find()
        if not prism:
            out("Prism Launcher isn't installed")
            return 1
        failed = 0
        for pack in instances.all_packs():
            try:
                out(f"{pack.name} -> {prism.write_instance(pack.spec())}")
            except Exception as e:
                failed += 1
                out(f"Couldn't put {pack.name} into Prism Launcher: {e}")
        return 1 if failed else 0
    u = Updater(out)
    if command == "apply":
        u.apply_pending()
        notify(u.summary)
        return 0
    if "--once-per-boot" in args:
        try:
            with open("/proc/sys/kernel/random/boot_id") as f:
                boot = f.read().strip()
        except OSError:
            boot = None
        stamp = os.path.join(u.home, "last-boot")
        if boot and net.read_json(stamp, {}).get("boot") == boot:
            out("Already checked since this boot")
            return 0
        if boot:
            net.write_json(stamp, {"boot": boot})
    out("## Minecraft updater started")
    failed = u.check()
    notify(u.summary)
    out("## Minecraft updater finished")
    return 1 if failed else 0


def updates_main(args):
    """MC-OS Update's provider: count|update."""
    command = args[0] if args else ""
    if command == "count":
        u = Updater(lambda line: None)
        count = 0
        kb = keybinds.builds()
        for pack in instances.all_packs():
            if pack.auto_update:
                try:
                    if u.has_updates(u.plan(pack, kb=kb)):
                        count += 1
                except Exception:
                    pass
        print(count)
        return 0
    if command == "update":
        return main(["check"])
    print("usage: mcos-launcher --updates count|update", file=sys.stderr)
    return 2
