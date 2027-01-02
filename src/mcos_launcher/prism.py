# SPDX-License-Identifier: GPL-3.0-or-later
"""Prism Launcher, unmodified, does the actual starting of Minecraft (and its Microsoft sign-in).

Each launcher pack gets a Prism instance named "mcos-FOLDER" whose minecraft/ folder links to the
pack's folder, so mods are never copied. Prism never shows up on the real screen: it runs on a
virtual screen (xscreen) and the launcher shows Prism's windows inside its own window when Prism
has something to show (sign-in, a question). Without Xvfb it runs with Qt's offscreen platform.
On Windows and Mac it always does, except for the sign-in, which its own window does there."""

import json
import os
import re
import shutil
import subprocess
import threading
import time

from . import ini, osdep, paths, procs

FLATPAK_ID = "org.prismlauncher.PrismLauncher"
HIDDEN_MARK = "MCOS_HIDDEN_PRISM=1"

LOADER_UIDS = {
    "fabric": "net.fabricmc.fabric-loader",
    "quilt": "org.quiltmc.quilt-loader",
    "forge": "net.minecraftforge",
    "neoforge": "net.neoforged",
}

# lines Minecraft logs once its window is up / at the title screen / when it crashed
WINDOW_OPEN = re.compile(r"Backend library: LWJGL|Sound engine started|OpenAL initialized|"
                         r"Created: \d+x\d+x\d+ minecraft:textures/atlas/")
STOPPING = re.compile(r"\]: Stopping!\s*$", re.M)
CRASHED = re.compile(r"---- Minecraft Crash Report ----|#@!@# Game crashed!|Game crashed! Crash report saved to|"
                     r"net\.fabricmc\.loader\.impl\.FormattedException|Incompatible mods found!|"
                     r"Mixin apply for mod .* failed|Missing or unsupported mandatory dependencies")
QT_NOISE = re.compile(r"This plugin does not support|QLayout: Attempting to add|Component list save performed|"
                      r"dlopen\(\) failed|propagateSizeHints|i18n\.prismlauncher\.org|Translations Index")


class PrismError(Exception):
    pass


class Prism:
    def __init__(self, command, data_dir, flatpak=False):
        self.command = list(command)
        self.data_dir = data_dir
        self.flatpak = flatpak

    @classmethod
    def find(cls):
        """The Prism Launcher to use, or None if there's none."""
        override = os.environ.get("MCOS_PRISM_COMMAND")
        if not osdep.LINUX:
            program = override or osdep.prism_program()
            data = os.path.join(osdep.app_data(), "PrismLauncher")
            return cls([program, "--dir", data], data) if os.path.isfile(program) else None
        candidates = [override] if override else []
        candidates += [shutil.which("prismlauncher"), "/usr/lib/mcos-launcher/prism/bin/prismlauncher"]
        for c in candidates:
            if c and os.path.isfile(c) and os.access(c, os.X_OK):
                return cls([c], os.path.join(paths.data_home(), "PrismLauncher"))
        home = os.path.expanduser("~")
        if (os.path.isdir(f"/var/lib/flatpak/app/{FLATPAK_ID}")
                or os.path.isdir(os.path.join(paths.data_home(), "flatpak/app", FLATPAK_ID))):
            return cls(["flatpak", "run", FLATPAK_ID],
                       os.path.join(home, ".var/app", FLATPAK_ID, "data/PrismLauncher"), True)
        return None

    # ---- settings and accounts ----

    @property
    def cfg(self):
        return os.path.join(self.data_dir, "prismlauncher.cfg")

    def instances_dir(self):
        value = ini.get(ini.read_lines(self.cfg), "General", "InstanceDir")
        if value and os.path.isabs(value):
            return value
        return os.path.join(self.data_dir, value or "instances")

    def log_file(self):
        newer = os.path.join(self.data_dir, "logs", "PrismLauncher-0.log")
        return newer if os.path.exists(newer) else os.path.join(self.data_dir, "PrismLauncher-0.log")

    def accounts(self):
        """The Microsoft accounts Prism has: [{id, name, active, owns, token, expires}]."""
        try:
            with open(os.path.join(self.data_dir, "accounts.json"), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return []
        out = []
        for a in data.get("accounts", []) if isinstance(data, dict) else []:
            if not isinstance(a, dict) or str(a.get("type", "")).upper() != "MSA":
                continue
            profile = a.get("profile") if isinstance(a.get("profile"), dict) else {}
            if not profile.get("id"):
                continue
            ent = a.get("entitlement") if isinstance(a.get("entitlement"), dict) else {}
            ygg = a.get("ygg") if isinstance(a.get("ygg"), dict) else {}
            out.append({
                "id": profile["id"],
                "name": profile.get("name") or "",
                "active": bool(a.get("active")),
                "owns": ent.get("ownsMinecraft", True) is not False,
                "token": ygg.get("token"),
                "expires": ygg.get("exp"),
                "skin": (profile.get("skin") or {}) if isinstance(profile.get("skin"), dict) else {},
                "capes": profile.get("capes") or [],
            })
        return out

    def playable_account(self):
        """The account to play with: the active one if it owns Minecraft, else the first that does."""
        owning = [a for a in self.accounts() if a["owns"]]
        for a in owning:
            if a["active"]:
                return a
        return owning[0] if owning else None

    def is_set_up(self):
        return os.path.isfile(self.cfg) and self.playable_account() is not None

    def prepare(self):
        """Settings that keep Prism out of sight and never waiting on a question nobody sees."""
        os.makedirs(self.data_dir, exist_ok=True)
        lines = ini.read_lines(self.cfg)
        values = {
            "ShowConsole": "false",
            "ShowConsoleOnError": "false",
            "AutoCloseConsole": "true",
            "CloseAfterLaunch": "false",
            "QuitAfterGameStop": "true",
            # Java: Prism downloads and picks the right one itself (without these it asks, again
            # whenever the computer's name changes)
            "AutomaticJavaDownload": "true",
            "AutomaticJavaSwitch": "true",
            "UserAskedAboutAutomaticJavaDownload": "true",
            "IgnoreJavaWizard": "true",
        }
        for key, default in (("Language", "en_US"), ("ApplicationTheme", "system"), ("IconTheme", "flat")):
            if not ini.get(lines, "General", key):
                values[key] = default
        if ini.get(lines, "General", "PastebinURL"):
            values["PastebinURL"] = None
        ini.write(self.cfg, ini.set_values(lines, "General", values))

    # ---- instances ----

    @staticmethod
    def instance_id(game_dir):
        return "mcos-" + re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(os.path.normpath(game_dir)))

    def write_instance(self, spec, instance_id=None, instances_dir=None):
        """Writes (or refreshes) Prism's copy of a pack. Returns the Prism instance id."""
        iid = instance_id or self.instance_id(spec["game_dir"])
        folder = os.path.join(instances_dir or self.instances_dir(), iid)
        loader = spec.get("loader")
        uid = LOADER_UIDS.get(loader) if loader else None
        if loader and not uid:
            raise PrismError(f"Prism Launcher can't run {loader} packs")
        if loader and not spec.get("loader_version"):
            raise PrismError(f"The pack doesn't say which {loader} version it uses")
        os.makedirs(folder, exist_ok=True)
        components = [{"uid": "net.minecraft", "version": spec["minecraft"], "important": True}]
        if uid in ("net.fabricmc.fabric-loader", "org.quiltmc.quilt-loader"):
            components.append({"uid": "net.fabricmc.intermediary", "version": spec["minecraft"],
                               "dependencyOnly": True})
        if uid:
            version = spec["loader_version"]
            if version.startswith(spec["minecraft"] + "-"):
                version = version[len(spec["minecraft"]) + 1:]
            components.append({"uid": uid, "version": version})
        with open(os.path.join(folder, "mmc-pack.json"), "w", encoding="utf-8") as f:
            json.dump({"components": components, "formatVersion": 1}, f, indent=4)
        cfg = os.path.join(folder, "instance.cfg")
        values = {
            "InstanceType": "OneSix",
            "name": spec["name"],
            "ManagedPack": "false",
        }
        memory = spec.get("memory")
        values["OverrideMemory"] = "true" if memory else None
        values["MaxMemAlloc"] = str(memory) if memory else None
        values["MinMemAlloc"] = str(min(512, memory)) if memory else None
        if spec.get("account"):
            values["UseAccountForInstance"] = "true"
            values["InstanceAccountId"] = spec["account"]
        java = spec.get("java")
        values["OverrideJava"] = "true" if java else "false"
        values["OverrideJavaLocation"] = "true" if java else "false"
        values["JavaPath"] = java or None
        values["IgnoreJavaCompatibility"] = "true" if java else None
        if loader == "fabric":
            # Fabric's own error window would open on the virtual screen; the launcher explains instead
            values["OverrideJavaArgs"] = "true"
            values["JvmArgs"] = "-Dfabric.noGui=true"
        if spec.get("wrapper"):
            # the game goes to the real screen even though Prism runs on the virtual one; the
            # player's own (MC OS keybind sync) commands from Prism's settings keep running
            glob = ini.read_lines(self.cfg)
            values["OverrideCommands"] = "true"
            values["WrapperCommand"] = spec["wrapper"]
            values["PreLaunchCommand"] = ini.get(glob, "General", "PreLaunchCommand") or None
            values["PostExitCommand"] = ini.get(glob, "General", "PostExitCommand") or None
        else:
            values["OverrideCommands"] = None
            values["WrapperCommand"] = None
        ini.update(cfg, "General", values)
        link = os.path.join(folder, "minecraft")
        target = os.path.abspath(spec["game_dir"])
        if osdep.is_link(link):
            if not osdep.links_to(link, target):
                os.unlink(link)
                osdep.link(target, link)
        elif os.path.exists(link):
            raise PrismError(f"{link} is a real folder, not MC OS's link to the pack; leaving it alone")
        else:
            osdep.link(target, link)
        if self.flatpak:
            subprocess.run(["flatpak", "override", "--user", f"--filesystem={target}", FLATPAK_ID],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return iid

    def remove_instance(self, game_dir):
        folder = os.path.join(self.instances_dir(), self.instance_id(game_dir))
        if os.path.isdir(folder):
            link = os.path.join(folder, "minecraft")
            if osdep.is_link(link):
                os.unlink(link)  # never follow it: that's the player's pack
            shutil.rmtree(folder, ignore_errors=True)

    # ---- running Prism out of sight ----

    def environment(self, screen=None, url_file=None):
        env = dict(os.environ)
        env["MCOS_HIDDEN_PRISM"] = "1"
        if not osdep.LINUX:
            for name in [n for n in env if n.startswith(("QT_", "QML", "_PYI", "DYLD_"))]:
                env.pop(name)  # this program's own Qt, not Prism's
            if screen is None:
                env["QT_QPA_PLATFORM"] = "offscreen"
            return env
        # the game itself goes back to the real screen (libexec/game-env)
        for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM", "PATH"):
            env["MCOS_REAL_" + name] = os.environ.get(name, "")
        if screen is not None and screen.running():
            env["DISPLAY"] = screen.name
            env.pop("WAYLAND_DISPLAY", None)
            env["QT_QPA_PLATFORM"] = "xcb"
        else:
            env["QT_QPA_PLATFORM"] = "offscreen"
        env.pop("QT_SCALE_FACTOR", None)
        if url_file:
            # links Prism opens (Microsoft sign-in) come to the launcher's window
            shim = os.path.join(paths.runtime(), "shim")
            os.makedirs(shim, exist_ok=True)
            link = os.path.join(shim, "xdg-open")
            if not os.path.islink(link) or os.readlink(link) != paths.libexec("open-url"):
                try:
                    os.unlink(link)
                except OSError:
                    pass
                os.symlink(paths.libexec("open-url"), link)
            env["PATH"] = shim + os.pathsep + env.get("PATH", "")
            env["MCOS_LAUNCHER_URL_FILE"] = url_file
            env["BROWSER"] = link
            # Desktop integrations (KDE's KIO, GNOME, the xdg portal over D-Bus) would open the page in
            # the computer's browser themselves and never reach the hand-off above: Prism gets plain Qt
            for name in ("QT_QPA_PLATFORMTHEME", "XDG_CURRENT_DESKTOP", "DESKTOP_SESSION", "KDE_FULL_SESSION",
                         "KDE_SESSION_VERSION", "GNOME_DESKTOP_SESSION_ID", "GTK_USE_PORTAL", "QT_USE_PORTAL"):
                env.pop(name, None)
            env["QT_QPA_PLATFORMTHEME"] = "mcos-plain"  # no such theme: Qt's own generic one
            env["DBUS_SESSION_BUS_ADDRESS"] = "disabled:"
        return env

    def start_hidden(self, args, screen=None, url_file=None):
        os.makedirs(self.data_dir, exist_ok=True)
        log = open(os.path.join(self.data_dir, "mcos-play.log"), "ab")
        try:
            return subprocess.Popen(self.command + list(args), env=self.environment(screen, url_file),
                                    stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    start_new_session=True)
        finally:
            log.close()

    def stop_hidden(self, keep_games=True):
        """Stops Prisms this launcher started out of sight (Prism runs once per data folder: a
        leftover one would be handed the next launch)."""
        for pid in procs.all_pids():
            command = procs.cmdline(pid)
            args = " ".join(command).lower()
            folders = [v for k, v in zip(command, command[1:]) if k == "--dir"]
            if "prismlauncher" not in args or any(f != self.data_dir for f in folders):
                continue  # --dir: the Minecraft updater's test runs, which stop themselves
            if HIDDEN_MARK not in procs.environ(pid):
                continue
            if keep_games and any(procs.is_game(k) for k in procs.descendants(pid)):
                continue
            procs.stop_tree(pid)

    def game_pid(self, iid, game_dir, strict=False):
        """The game Prism runs for instance iid. strict: only by the instance id (when another copy of
        the same pack may be running from the same folder)."""
        try:
            real = None if strict else os.path.realpath(game_dir)
        except OSError:
            real = None
        marker = f"/instances/{iid}/"
        for pid in procs.all_pids():
            command = procs.cmdline(pid)
            args = " ".join(command).replace("\\", "/")
            if "org.prismlauncher.EntryPoint" not in args or procs.is_wrapper(command) or procs.zombie(pid):
                continue
            if marker in args or (real and osdep.same_path(procs.cwd(pid) or os.sep, real)):
                return pid
        return None

    def free_instance_id(self, game_dir):
        """Prism runs an instance once at a time: a pack that's already running starts again as
        another Prism instance (same game folder)."""
        base = self.instance_id(game_dir)
        for n in range(1, 10):
            iid = base if n == 1 else f"{base}-{n}"
            if self.game_pid(iid, game_dir, strict=True) is None:
                return iid
        return base

    def log_tail(self, lines=15):
        try:
            with open(self.log_file(), encoding="utf-8", errors="replace") as f:
                all_lines = f.read().splitlines()
        except OSError:
            return ""
        useful = [l.strip() for l in all_lines if not QT_NOISE.search(l)
                  and any(w in l for w in ("Critical", "Warning", "rror", "ailed"))]
        return "\n".join((useful or all_lines)[-lines:])


def end_when_idle(pid, quiet=60, longest=3600):
    """Ends a game process that closed its window but keeps running, once it hasn't written anything
    to the disk for `quiet` seconds (a world or a replay being saved is never cut off)."""
    last, since, start = procs.write_bytes(pid), time.time(), time.time()
    while procs.alive(pid) and time.time() - start < longest:
        time.sleep(5)
        now = procs.write_bytes(pid)
        if now != last:
            last, since = now, time.time()
        elif time.time() - since >= quiet:
            procs.stop_tree(pid)
            return


class Launch:
    """A game being started by a hidden Prism."""

    STALL = 60  # seconds without download or log progress: Prism waits on a question

    def __init__(self, prism, iid, game_dir, args, screen, shared_folder=False):
        self.prism = prism
        self.iid = iid
        self.game_dir = game_dir
        # another copy of this pack runs from the same folder: its log says nothing about this one
        self.shared_folder = shared_folder
        self.pid = None
        self.args = args
        self.screen = screen
        self.started = time.time()
        self.ooms = procs.out_of_memory_kills()
        try:
            os.unlink(self._exit_code_file())
        except OSError:
            pass
        self.process = prism.start_hidden(args, screen)
        self.detail = ""
        self.retried = False

    def _exit_code_file(self):
        return os.path.join(self.prism.instances_dir(), self.iid, "mcos-exit-code")

    def ending(self):
        """How the game ended, for crash.crashed(): its exit code (None if nobody saw it), whether the
        system closed a program because the memory ran out, and whether another copy shares its log."""
        try:
            with open(self._exit_code_file(), encoding="utf-8") as f:
                code = int(f.read())
        except (OSError, ValueError):
            code = None
        return {"code": code, "out_of_memory": procs.out_of_memory_kills() > self.ooms,
                "shared": self.shared_folder}

    def _game_running(self):
        if self.shared_folder:
            self.pid = self.prism.game_pid(self.iid, self.game_dir, strict=True)
            return self.pid is not None
        latest = os.path.join(self.game_dir, "logs", "latest.log")
        try:
            if os.path.getmtime(latest) >= self.started:
                return True
        except OSError:
            pass
        if any(procs.is_game(k) for k in procs.descendants(self.process.pid)):
            return True
        return self.prism.game_pid(self.iid, self.game_dir) is not None

    def _activity(self):
        stamp = 0
        try:
            stamp += os.path.getsize(self.prism.log_file())
        except OSError:
            pass
        for name in ("libraries", "assets", "meta", "java", "cache"):
            root = os.path.join(self.prism.data_dir, name)
            for dirpath, dirnames, _ in os.walk(root):
                try:
                    stamp += int(os.path.getmtime(dirpath))
                except OSError:
                    pass
                if dirpath.count(os.sep) - root.count(os.sep) >= 5:
                    dirnames[:] = []
        return stamp

    def wait_for_game(self, status=lambda text: None, question=lambda: None, cancelled=lambda: False):
        """Blocks until the game runs ("started"), Prism stops ("failed"), the player cancels
        ("cancelled"). question() is called when Prism shows a window that needs an answer
        (or seems stuck on one) and returns when it's answered."""
        last_activity = time.time()
        last_stamp = self._activity()
        last_check = 0
        while True:
            time.sleep(1)
            if cancelled():
                self.stop()
                return "cancelled"
            if self._game_running():
                return "started"
            if self.process.poll() is not None and self.process.returncode != 0:
                # another Prism (one runs per data folder) was handed the launch and dropped it
                if not self.retried and time.time() - self.started < 30:
                    self.retried = True
                    self.prism.stop_hidden()
                    self.process = self.prism.start_hidden(self.args, self.screen)
                    last_activity = time.time()
                    continue
                self.detail = self.prism.log_tail()
                return "failed"
            if self.screen is not None and self.screen.questions():
                question()
                last_activity = time.time()
                continue
            now = time.time()
            if now - last_check < 5:
                continue
            last_check = now
            stamp = self._activity()
            if stamp != last_stamp:
                last_stamp = stamp
                last_activity = now
                status("Getting Minecraft ready…")
            elif now - last_activity > self.STALL:
                if self.screen is not None and self.screen.windows():
                    question()
                    last_activity = time.time()
                    continue
                self.detail = self.prism.log_tail()
                self.stop()
                return "stuck"

    def wait_for_window(self, timeout=180):
        if self.pid is None:
            self.pid = self.prism.game_pid(self.iid, self.game_dir, strict=True)
        if self.shared_folder:
            time.sleep(20)  # the log is the other copy's too: give the window a moment
            return
        latest = os.path.join(self.game_dir, "logs", "latest.log")
        until = time.time() + timeout
        while time.time() < until:
            try:
                with open(latest, encoding="utf-8", errors="replace") as f:
                    text = f.read()
                if WINDOW_OPEN.search(text) or CRASHED.search(text):
                    return
            except OSError:
                pass
            # (Prism can stay open after a crash, with a message on its hidden screen)
            if (self.process.poll() is not None or os.path.exists(self._exit_code_file())) and not self._game_alive():
                return
            time.sleep(0.5)

    def _game_alive(self):
        if self.pid:
            return procs.alive(self.pid)
        if self.shared_folder:
            return self.prism.game_pid(self.iid, self.game_dir, strict=True) is not None
        return (procs.running_in(self.game_dir) is not None
                or self.prism.game_pid(self.iid, self.game_dir) is not None)

    def _said_stopping(self):
        """Minecraft wrote "Stopping!" (its window closed) in this game's own log."""
        if self.shared_folder:
            return False  # the log is shared with another copy of the pack
        latest = os.path.join(self.game_dir, "logs", "latest.log")
        try:
            if os.path.getmtime(latest) < self.started:
                return False
            with open(latest, "rb") as f:
                f.seek(max(0, os.path.getsize(latest) - 65536))
                tail = f.read().decode("utf-8", "replace")
        except OSError:
            return False
        return STOPPING.search(tail) is not None

    def wait_for_exit(self, linger=20):
        """Returns when the game has ended. A game whose window closed but whose Java keeps running
        (a mod's thread that never stops) is stopped after `linger` seconds."""
        seen = False
        gone = 0
        stopping_since = None
        while True:
            time.sleep(2)
            running = self._game_alive()
            seen |= running
            if running:
                gone = 0
                if stopping_since is None and self._said_stopping():
                    stopping_since = time.time()
                elif stopping_since is not None and time.time() - stopping_since > linger:
                    # closed for the player; the Java may still be saving the world or a replay,
                    # so it's only ended once it has stopped writing to the disk
                    pid = self._game_process()
                    if pid:
                        threading.Thread(target=end_when_idle, args=(pid,), daemon=True).start()
                    return
                continue
            if (seen and (gone := gone + 1) >= 2) or (not seen and self.process.poll() is not None):
                return
            if not seen and self._said_stopping():
                # the game was never found by its process (it ran, it said goodbye): don't wait on Prism
                if stopping_since is None:
                    stopping_since = time.time()
                elif time.time() - stopping_since > linger:
                    return

    def _game_process(self):
        return self.pid or self.prism.game_pid(self.iid, self.game_dir, strict=self.shared_folder) \
            or procs.running_in(self.game_dir)

    def stop(self):
        procs.stop_tree(self.process.pid)
        pid = self.pid or self.prism.game_pid(self.iid, self.game_dir, strict=self.shared_folder)
        if pid:
            procs.stop_tree(pid)
        self.prism.stop_hidden(keep_games=False)
