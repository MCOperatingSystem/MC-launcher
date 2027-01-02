# SPDX-License-Identifier: GPL-3.0-or-later
"""After a crash: reads the crash report and logs, says in plain words what went wrong, and fixes
what can be fixed safely (missing mods, memory, Java). Turning a mod off or resetting a settings
file is offered as a button, never done by itself."""

import glob
import json
import os
import re
import shutil
import zipfile

from . import content, modrinth, net, osdep

MOD = r"(?:Mod )?'([^'\n]*)' \(([^)\s]+)\) (\S+)"
OTHER = r"(?:mod )?(?:'([^'\n]*)' \(([^)\s]+)\)|([\w.\-]+))"
FABRIC_REQUIRES = re.compile(MOD + r" requires (.+?) of " + OTHER +
                             r", (which is missing|but only the wrong versions? (?:is|are) present: ([^\n]+?)!|"
                             r"which can't be loaded due to other constraints)")
FABRIC_BREAKS = re.compile(MOD + r" is incompatible with (.+?) of " + OTHER + ",")
FORGE_DEPENDENCY = re.compile(r"Mod ID: '([^']+)', Requested by: '([^']+)', Expected range: '([^']*)', "
                              r"Actual version: '([^']*)'")
NEOFORGE_REQUIRES = re.compile(r"Mod ([\w\-]+) requires ([\w\-]+) ([^\n]*)\n\s*Currently, ([\w\-]+) is "
                               r"(not installed|[^\n]+)")
FORGE_SUSPECTED = re.compile(r"Suspected Mods?:\s*([^\n]+)")
FORGE_SUSPECTED_MOD = re.compile(r"([^,(]+?)\s*\(([\w\-]+)\)")
JAVA_CLASS_VERSION = re.compile(r"UnsupportedClassVersionError.*?class file version (\d+)(?:\.\d+)?")
JAVA_TOO_NEW = re.compile(r"Unsupported class file major version (\d+)|Unsupported Java version|"
                          r"java\.lang\.ClassCastException: class jdk\.internal\.loader\.ClassLoaders\$AppClassLoader")
PRISM_JAVA = re.compile(r"following Java versions? for this instance:\s*\n?\s*Java version (\d+)")
OUT_OF_MEMORY = re.compile(r"java\.lang\.OutOfMemoryError(?!: unable to create)")
TOO_MUCH_MEMORY = re.compile(r"Could not reserve enough space for (?:object heap|\d+KB)|"
                             r"There is insufficient memory for the Java Runtime Environment|Invalid maximum heap size")
MIXIN_MOD = re.compile(r"Mixin apply for mod ([\w\-]+) failed|Mixin \[[^\]]+\] from mod ([\w\-]+)|"
                       r"[\w.]+\.json:[\w.$]+ from mod ([\w\-]+)")
ENTRYPOINT = re.compile(r"Could not execute entrypoint stage '\w+' due to errors, provided by '([\w\-]+)'")
MIXIN_HANDLER = re.compile(r"\$[a-z]{3}\d{3}\$([a-z0-9_\-]+)\$")
FRAME = re.compile(r"^\s+at (?:[\w.\-]+/)*([\w$.]+)\.([\w$<>]+)\(", re.M)
CONFIG_FILE = re.compile(r"(config[/\\][^\s:'\"\]\[)]+\.(?:json5?|toml|properties|cfg|ya?ml|txt|snbt))")
CONFIG_ERROR = re.compile(r"JsonSyntaxException|MalformedJsonException|ParsingException|JsonParseException|"
                          r"Failed to (?:load|read|parse)[^\n]*config|ConfigLoadingException|Error loading config|"
                          r"Failed loading config|IllegalStateException: Not a JSON Object")
GRAPHICS = re.compile(r"GLFW error (?:65542|65543)|Pixel format not accelerated|No OpenGL context|"
                      r"GLX: Failed to create context|Failed to create the GLFW window|Minecraft requires OpenGL|"
                      r"libGL error")
NETWORK = re.compile(r"(?i)(?:failed to download|network error|host not found|HostNotFoundError|"
                     r"UnknownHostException|connection refused|timed out)[^\n]*")
NOT_MODS = ("java.", "javax.", "jdk.", "sun.", "com.sun.", "net.minecraft.", "com.mojang.", "net.fabricmc.loader.",
            "org.quiltmc.loader.", "org.spongepowered.", "org.lwjgl.", "io.netty.", "com.google.", "org.apache.",
            "it.unimi.", "net.minecraftforge.fml.", "cpw.mods.", "net.neoforged.fml.", "net.neoforged.neoforge.",
            "net.minecraftforge.eventbus.", "net.neoforged.bus.", "org.objectweb.", "oshi.",
            "com.llamalad7.mixinextras.", "kotlin.", "org.prismlauncher.", "org.multimc.",
            "net.fabricmc.fabric.impl.base.", "org.slf4j.", "org.joml.")
PLATFORM_IDS = {"minecraft", "java", "fabricloader", "fabric-loader", "quilt_loader", "forge", "neoforge",
                "mixinextras", "fabric", "fabric-api", "quilted_fabric_api", "fml"}
LOADER_IDS = {"fabricloader", "fabric-loader", "quilt_loader", "forge", "neoforge", "fml"}
# mod ids whose Modrinth project has another slug
KNOWN_SLUGS = {"fabric": "fabric-api", "fabric-api": "fabric-api", "cloth-config2": "cloth-config",
               "cloth_config": "cloth-config", "fabric-language-kotlin": "fabric-language-kotlin",
               "architectury": "architectury-api", "geckolib": "geckolib", "yet_another_config_lib_v3": "yacl",
               "owo": "owo-lib", "placeholder-api": "placeholder-api", "modmenu": "modmenu"}


class ModJar:
    def __init__(self, file, path, ids, names, packages, version=None, depends=None, breaks=None):
        self.file, self.path, self.ids, self.names, self.packages = file, path, ids, names, packages
        self.version = version
        self.depends = depends or {}  # mod id -> version ranges (any one of them)
        self.breaks = breaks or {}


def _ranges(value):
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)] or ["*"]
    return [value] if isinstance(value, str) else ["*"]


def _quilt_ranges(entries):
    out = {}
    for e in entries or []:
        if isinstance(e, str):
            out[e.split("@")[0].lower()] = ["*"]
        elif isinstance(e, dict) and e.get("id"):
            v = e.get("versions", "*")
            out[e["id"].split(":")[-1].lower()] = _ranges(v.get("any") if isinstance(v, dict) else v)
    return out


def read_jar(path, classes=True):
    ids, names, packages = set(), [], set()
    version, depends, breaks = None, {}, {}
    try:
        with zipfile.ZipFile(path) as z:
            for meta in ("fabric.mod.json", "quilt.mod.json"):
                if meta in z.namelist():
                    try:
                        data = json.loads(z.read(meta).decode("utf-8", "replace"), strict=False)
                    except ValueError:
                        continue
                    if meta == "quilt.mod.json":
                        data = data.get("quilt_loader", {})
                        name = (data.get("metadata") or {}).get("name")
                        depends.update(_quilt_ranges(data.get("depends")))
                        breaks.update(_quilt_ranges(data.get("breaks")))
                    else:
                        name = data.get("name")
                        for key, into in (("depends", depends), ("breaks", breaks)):
                            if isinstance(data.get(key), dict):
                                into.update({k.lower(): _ranges(v) for k, v in data[key].items()})
                    if data.get("id"):
                        ids.add(data["id"].lower())
                        version = version or (str(data["version"]) if data.get("version") else None)
                    if name:
                        names.append(name)
            for meta in ("META-INF/mods.toml", "META-INF/neoforge.mods.toml"):
                if meta in z.namelist():
                    text = z.read(meta).decode("utf-8", "replace")
                    ids.update(i.lower() for i in re.findall(r'modId\s*=\s*"([^"]+)"', text))
                    names += re.findall(r'displayName\s*=\s*"([^"]+)"', text)
            for n in (z.namelist() if classes else ()):
                if n.endswith(".class") and "/" in n and not n.startswith("META-INF"):
                    packages.add(".".join(n.split("/")[:-1]))
    except (zipfile.BadZipFile, OSError, KeyError):
        pass
    return ModJar(os.path.basename(path), path, ids, names, packages, version, depends, breaks)


# ---- Fabric version ranges ("<=1.11.4", ">=0.9 <1.0", "1.2.x", "^1.2", "~1.2", "*") ----

def _parts(v):
    v = (v or "").split("+", 1)[0]
    main, _, pre = v.partition("-")
    out = []
    for x in main.split("."):
        out.append((0, int(x), "") if x.isdigit() else (1, 0, x))
    return out, pre


def compare_versions(a, b):
    (pa, prea), (pb, preb) = _parts(a), _parts(b)
    n = max(len(pa), len(pb))
    pa += [(0, 0, "")] * (n - len(pa))
    pb += [(0, 0, "")] * (n - len(pb))
    if pa != pb:
        return -1 if pa < pb else 1
    if prea == preb:
        return 0
    if not prea or not preb:  # a release is newer than its betas
        return 1 if not prea else -1
    return -1 if prea < preb else 1


def _term(version, term):
    term = term.strip()
    if term in ("*", ""):
        return True
    for op in (">=", "<=", ">", "<", "=", "^", "~"):
        if term.startswith(op):
            want = term[len(op):].strip()
            c = compare_versions(version, want)
            if op == ">=":
                return c >= 0
            if op == "<=":
                return c <= 0
            if op == ">":
                return c > 0
            if op == "<":
                return c < 0
            if op == "=":
                return c == 0
            keep = 1 if op == "^" else 2
            head = [x[1] if x[0] == 0 else x[2] for x in _parts(version)[0][:keep]]
            return c >= 0 and head == [x[1] if x[0] == 0 else x[2] for x in _parts(want)[0][:keep]]
    if ".x" in term or term.endswith(".X"):
        prefix = term.split(".x")[0].split(".X")[0]
        return (version or "").split("+")[0] == prefix or (version or "").startswith(prefix + ".")
    return compare_versions(version, term) == 0


def in_range(version, ranges):
    """True when the version matches any of the ranges (each range: all its space-separated terms)."""
    if not version:
        return True
    return any(all(_term(version, t) for t in r.split()) for r in ranges)


def conflict(a, b):
    """Why ModJar a and ModJar b can't be loaded together, or None."""
    for x, y in ((a, b), (b, a)):
        for i in y.ids:
            if i in x.breaks and in_range(y.version, x.breaks[i]):
                return f"{x.file} breaks {y.file}"
            if i in x.depends and not in_range(y.version, x.depends[i]):
                return f"{x.file} needs another version of {y.file}"
    return None


class Problem:
    def __init__(self, kind, mod=None, mod_name=None, **info):
        self.kind = kind
        self.mod = mod
        self.mod_name = mod_name
        self.other = info.get("other")
        self.other_name = info.get("other_name")
        self.version_needed = info.get("version_needed")
        self.java = info.get("java")
        self.file = info.get("file")
        self.detail = info.get("detail")
        self.log = info.get("log")  # the log's own words, shown when nothing better is known

    def key(self):
        return (self.kind, (self.mod or "").lower(), (self.other or "").lower(), self.file)

    def _m(self):
        return self.mod_name or self.mod or "a mod"

    def _o(self):
        return self.other_name or self.other or "another mod"

    def title(self):
        k = self.kind
        return {
            "missing_mod": f"{self._m()} needs {self._o()}, which isn't installed.",
            "other_version": f"{self._m()} needs a different version of {self._o()}.",
            "wrong_minecraft": f"{self._m()} is made for a different Minecraft version.",
            "old_loader": f"{self._m()} needs a newer mod loader.",
            "java_too_old": f"{self._m() if self.mod else 'Minecraft'} needs a newer Java"
                            + (f" (Java {self.java})" if self.java else "") + ".",
            "java_too_new": "This Minecraft version doesn't work with the Java it was started with.",
            "out_of_memory": "Minecraft ran out of memory (RAM).",
            "too_much_memory": "Minecraft asked for more memory (RAM) than the computer has free.",
            "incompatible": f"{self._m()} and {self._o()} don't work together.",
            "mod_crashed": f"{self._m()} crashed the game.",
            "broken_config": f"A settings file is broken: {self.file}.",
            "graphics": "The graphics driver couldn't run Minecraft.",
            "no_internet": "Minecraft's files couldn't be downloaded.",
            "prism_stopped": "Minecraft didn't start.",
        }.get(k, "Minecraft crashed.")

    def explanation(self):
        k = self.kind
        return {
            "missing_mod": "Mods often need a helper mod to work.",
            "other_version": f"It wants {self.version_needed or 'another version'} of {self._o()}.",
            "wrong_minecraft": f"It wants Minecraft {self.version_needed or 'another version'}.",
            "old_loader": "The mod loader is what loads mods into Minecraft.",
            "java_too_old": "Java is the program Minecraft runs on.",
            "java_too_new": "Java is the program Minecraft runs on.",
            "out_of_memory": "Big modpacks need more memory than the game gets by default.",
            "too_much_memory": "Other programs are using the rest, or the setting is higher than the computer has.",
            "incompatible": "Their makers say these two mods can't be used at the same time.",
            "mod_crashed": "A newer version of the mod may fix it. If not, turn the mod off.",
            "broken_config": "Resetting it gives the mod its default settings back.",
            "graphics": "Make sure the graphics driver is installed and up to date. Shader and graphics "
                        "mods can also cause this.",
            "no_internet": "Check that the computer is connected to the internet, then try again.",
        }.get(k, self.detail or "No known cause was found.")


def collect_logs(pack, started, prism=None, ending=None):
    """The run's crash report, latest.log and Prism's log, as text, and how it ended (Launch.ending())."""
    out = {"crash": None, "latest": None, "prism": None, "ending": ending}
    reports = sorted(glob.glob(os.path.join(pack.folder, "crash-reports", "*.txt")), key=os.path.getmtime)
    if reports and os.path.getmtime(reports[-1]) >= started - 5:
        out["crash"] = _read(reports[-1])
    latest = os.path.join(pack.folder, "logs", "latest.log")
    if os.path.exists(latest) and os.path.getmtime(latest) >= started - 5:
        out["latest"] = _read(latest, tail=400_000)
    for hs in glob.glob(os.path.join(pack.folder, "hs_err_pid*.log")):
        if os.path.getmtime(hs) >= started - 5:
            out["crash"] = (out["crash"] or "") + "\n" + _read(hs, tail=100_000)
    if prism:
        out["prism"] = _read(prism.log_file(), tail=200_000)
    return out


def _read(path, tail=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        return text[-tail:] if tail else text
    except OSError:
        return None


PRISM_GAME_FAILED = re.compile(r"Game crashed\.|Process exited with code -?[1-9]|exited with code: ?-?[1-9]|"
                               r"Process crashed")
ERROR_LINE = re.compile(r"Exception|Error|Caused by|FAILED|failed|Incompatible|requires|crash", re.IGNORECASE)


# Exit codes of a game that was closed from outside: Alt+F4 or "end process" (SIGKILL, SIGTERM), Ctrl+C,
# the end of the session
CLOSED_FROM_OUTSIDE = (129, 130, 137, 143)
KILLED = 137
# Minecraft's own code for "the player quit, but something (often a mod) kept running for too long",
# which also leaves a crash report behind
SLOW_QUIT = 248  # -8
SERVER_CRASH = re.compile(r"Description: Exception in server tick loop")


def crashed(logs):
    """The game ended by a crash, not by the player closing it."""
    from .prism import CRASHED, STOPPING, WINDOW_OPEN
    ending = logs.get("ending") or {}
    code = ending.get("code")
    report, latest = logs.get("crash") or "", logs.get("latest") or ""
    window_opened = WINDOW_OPEN.search(latest) is not None
    if code == SLOW_QUIT or (code == 0 and window_opened):
        return False  # (it also ends with 0 when it couldn't open its window)
    if not ending.get("shared") and STOPPING.search(latest):
        # the player quit. Whatever went wrong while closing (a mod's leftover thread, the graphics
        # driver) isn't worth a crash screen, except a world that may not have been saved
        return SERVER_CRASH.search(report) is not None
    if report:
        return True
    if code in CLOSED_FROM_OUTSIDE:
        return code == KILLED and bool(ending.get("out_of_memory"))
    if code:
        return True
    if CRASHED.search(latest) and not window_opened:
        return True  # (a mod that only partly loaded writes some of these lines in a game that runs fine)
    if "---- Minecraft Crash Report ----" in latest or "Game crashed! Crash report" in latest:
        return True
    if PRISM_GAME_FAILED.search(logs.get("prism") or ""):
        return True
    # it never got as far as opening its window, and the log says something went wrong
    return bool(latest) and not window_opened and error_lines({"latest": latest}) is not None


def error_lines(logs, limit=12):
    """The lines of the logs that say what went wrong, for when no known cause is found."""
    for source in ("crash", "latest", "prism"):
        lines = [l.rstrip() for l in (logs.get(source) or "").splitlines()]
        picked = []
        for i, line in enumerate(lines):
            if ERROR_LINE.search(line) and "Narrator" not in line and "Realms" not in line:
                picked.append(re.sub(r"^\[[^\]]*\] \[[^\]]*\]: ", "", line.strip()))
                # the lines right under an exception say where it happened
                for follow in lines[i + 1:i + 3]:
                    if follow.strip().startswith(("at ", "- ", "Caused by")):
                        picked.append("    " + follow.strip())
            if len(picked) >= limit:
                break
        if picked:
            return "\n".join(dict.fromkeys(picked))[:2000]
    return None


def _name_of(jars, mod_id):
    for j in jars:
        if mod_id and mod_id.lower() in j.ids and j.names:
            return j.names[0]
    return mod_id


def diagnose(pack, logs, did_not_start=False):
    text = "\n".join(t for t in (logs.get("crash"), logs.get("latest")) if t)
    text = re.sub(r"§.", "", text).replace("\r", "")
    if did_not_start and logs.get("prism"):
        text += "\n" + logs["prism"]
    jars = [read_jar(m["path"]) for m in pack.content("mods") if not m["disabled"]]
    found = []

    def add(p):
        if all(p.key() != q.key() for q in found):
            found.append(p)

    def requirement(mod, mod_name, other, other_name, needed, missing):
        mod_name = mod_name or _name_of(jars, mod)
        other_name = other_name or _name_of(jars, other)
        o = other.lower()
        if o == "minecraft":
            add(Problem("wrong_minecraft", mod, mod_name, version_needed=needed))
        elif o == "java":
            n = re.search(r"(\d+)", needed or "")
            add(Problem("java_too_old", mod, mod_name, java=int(n.group(1)) if n else None))
        elif o in LOADER_IDS:
            add(Problem("old_loader", mod, mod_name, other=other, other_name=other_name))
        else:
            add(Problem("missing_mod" if missing else "other_version", mod, mod_name, other=other,
                        other_name=other_name, version_needed=needed))

    for m in FABRIC_REQUIRES.finditer(text):
        requirement(m.group(2), m.group(1), m.group(6) or m.group(7), m.group(5), m.group(4),
                    m.group(8).startswith("which is missing"))
    for m in FORGE_DEPENDENCY.finditer(text):
        requirement(m.group(2), None, m.group(1), None, m.group(3), "MISSING" in m.group(4))
    for m in NEOFORGE_REQUIRES.finditer(text):
        requirement(m.group(1), None, m.group(2), None, m.group(3).strip(), m.group(5).startswith("not installed"))
    for m in FABRIC_BREAKS.finditer(text):
        add(Problem("incompatible", m.group(2), m.group(1), other=m.group(6) or m.group(7), other_name=m.group(5)))

    m = JAVA_CLASS_VERSION.search(text)
    if m:
        add(Problem("java_too_old", java=int(m.group(1)) - 44))
    m = PRISM_JAVA.search(text)
    if m:
        add(Problem("java_too_old", java=int(m.group(1))))
    if JAVA_TOO_NEW.search(text) and not any(p.kind == "java_too_old" for p in found):
        add(Problem("java_too_new"))
    if TOO_MUCH_MEMORY.search(text):
        add(Problem("too_much_memory"))
    elif OUT_OF_MEMORY.search(text):
        add(Problem("out_of_memory"))

    lines = text.split("\n")
    for i, line in enumerate(lines):
        f = CONFIG_FILE.search(line)
        if f and "Correcting" not in line and any(CONFIG_ERROR.search(l) for l in lines[max(0, i - 2):i + 4]):
            add(Problem("broken_config", file=f.group(1).replace("\\", "/")))

    if not found:
        ids = []
        for m in MIXIN_MOD.finditer(text):
            ids.append(m.group(1) or m.group(2) or m.group(3))
        ids += ENTRYPOINT.findall(text)
        for m in FORGE_SUSPECTED.finditer(logs.get("crash") or ""):
            ids += [x.group(2) for x in FORGE_SUSPECTED_MOD.finditer(m.group(1))]
        if not ids:
            ids = stack_culprits(text, jars)
        for i in ids:
            if i and i.lower() not in PLATFORM_IDS and len([p for p in found if p.kind == "mod_crashed"]) < 2:
                add(Problem("mod_crashed", i, _name_of(jars, i)))
    if not found and GRAPHICS.search(text):
        add(Problem("graphics"))
    if not found and did_not_start and logs.get("prism"):
        n = NETWORK.search(logs["prism"])
        if n:
            add(Problem("no_internet", detail=n.group().strip()))
    if not found and did_not_start and not logs.get("latest") and not logs.get("crash"):
        add(Problem("prism_stopped", detail=_prism_reason(logs.get("prism"))))
    if not found and crashed(logs):
        d = re.search(r"Description: ([^\n]+)", logs.get("crash") or "")
        detail = d.group(1) if d else None
        if not detail and (logs.get("ending") or {}).get("out_of_memory"):
            detail = "The computer ran out of memory (RAM), so the system closed Minecraft. Close other programs."
        add(Problem("unknown", detail=detail))
    # what the game said, for anything the launcher can't fix by itself
    said = error_lines(logs) if found else None
    for p in found:
        if p.kind in ("unknown", "graphics", "mod_crashed", "incompatible", "broken_config") and not p.log:
            p.log = said
    return found


def _prism_reason(text):
    from .prism import QT_NOISE
    lines = [l.strip() for l in (text or "").splitlines()
             if not QT_NOISE.search(l) and any(w in l for w in ("Critical", "rror", "ailed"))]
    return lines[-1] if lines else None


def stack_culprits(text, jars):
    ids = []
    trace = re.search(r"(?m)^[\w.$]+(?:Exception|Error)[^\n]*\n(?:\s+at [^\n]+\n?)+", text)
    if not trace:
        return ids
    for frame in FRAME.finditer(trace.group(0)):
        h = MIXIN_HANDLER.search(frame.group(2))
        if h and h.group(1) not in PLATFORM_IDS:
            ids.append(h.group(1))
        else:
            cls = frame.group(1)
            if cls.startswith(NOT_MODS):
                continue
            pkg = cls.rsplit(".", 1)[0]
            for j in jars:
                if pkg in j.packages and j.ids:
                    ids.append(sorted(j.ids)[0])
                    break
        if len(set(ids)) >= 2:
            break
    return list(dict.fromkeys(ids))


# ---- fixing ----

def jar_of(pack, mod_id):
    for m in pack.content("mods"):
        if not m["disabled"] and mod_id and mod_id.lower() in read_jar(m["path"]).ids:
            return m
    return None


def automatic_fix(pack, problem, status=lambda s: None):
    """Fixes it if that's safe. Returns a sentence about what was done, or None."""
    k = problem.kind
    if k == "missing_mod" and problem.other:
        slug = KNOWN_SLUGS.get(problem.other.lower(), problem.other.lower().replace("_", "-"))
        try:
            proj = modrinth.project(slug)
        except net.NetError:
            proj = None
        if proj and proj.get("project_type") == "mod":
            try:
                added = content.install_modrinth(pack, proj["id"], "mods", status, title=proj.get("title"))
                return f"Added {', '.join(added)}."
            except content.InstallError:
                return None
        return None
    if k == "other_version" and problem.other:
        jar = jar_of(pack, problem.other)
        if jar and jar.get("source") == "modrinth" and jar.get("projectId"):
            try:
                content.install_modrinth(pack, jar["projectId"], "mods", status, title=jar.get("name"))
                return f"Updated {jar.get('name')}."
            except content.InstallError:
                pass
        if problem.mod:
            return make_compatible(pack, problem.mod, problem.other, status)
    if k == "incompatible" and problem.mod and problem.other:
        return make_compatible(pack, problem.mod, problem.other, status)
    if k == "out_of_memory":
        total = osdep.total_memory_mb()
        current = pack.memory or 2048
        new = min(current + 2048, max(2048, int(total * 0.6)))
        if new > current:
            pack.set(memory=new)
            return f"Gave Minecraft more memory ({new // 1024} GB)."
    if k == "too_much_memory" and pack.memory:
        new = max(1024, min(pack.memory - 1024, int(osdep.total_memory_mb() * 0.4)))
        pack.set(memory=new)
        return f"Gave Minecraft less memory ({new} MB)."
    if k in ("java_too_old", "java_too_new") and pack.java:
        pack.set(java=None)
        return "Let Prism pick and download the right Java."
    return None


def turn_off(pack, mod_id):
    jar = jar_of(pack, mod_id)
    if not jar:
        return None
    pack.set_disabled("mods", jar["file"], True)
    return jar.get("name") or jar["file"]


def needs_it(pack, mod_id):
    """The turned-on mods that can't run without mod_id, and the ones that need those, and so on:
    [(mod id, name)]. Turning mod_id off means turning these off too."""
    jars = [(m, read_jar(m["path"], classes=False)) for m in pack.content("mods") if not m["disabled"]]
    out, todo, seen = [], [mod_id.lower()], {mod_id.lower()}
    while todo:
        wanted = todo.pop()
        for m, j in jars:
            if wanted in j.depends and not (j.ids & seen):
                i = sorted(j.ids)[0]
                seen.update(j.ids)
                todo.append(i)
                out.append((i, m.get("name") or (j.names[0] if j.names else m["file"])))
    return out


# ---- two mods that don't work together: find versions of them that do ----

def _project_of(pack, entry, jar):
    if entry.get("source") == "modrinth" and entry.get("projectId"):
        return entry["projectId"]
    for i in sorted(jar.ids):
        slug = KNOWN_SLUGS.get(i, i.replace("_", "-"))
        try:
            proj = modrinth.project(slug)
        except net.NetError:
            continue
        if proj and proj.get("project_type") == "mod":
            return proj["id"]
    return None


def _versions_around(pack, project_id, current_file):
    """(newer, older) Modrinth versions of a project for the pack, newest first."""
    vs = [v for v in modrinth.versions(project_id, modrinth.mod_loaders(pack.loader), pack.minecraft)
          if pack.minecraft in v.get("game_versions", []) and modrinth.primary_file(v)]
    at = next((i for i, v in enumerate(vs)
               if net.safe_name(modrinth.primary_file(v)["filename"]) == current_file), None)
    if at is None:
        return vs, []
    return vs[:at], vs[at + 1:]


def _try_version(v, other, scratch, status, name):
    f = modrinth.primary_file(v)
    status(f"Trying {name} {v.get('version_number')}…")
    path = os.path.join(scratch, net.safe_name(f["filename"]))
    net.download(f["url"], path, sha1=f["hashes"].get("sha1"), sha512=f["hashes"].get("sha512"))
    return conflict(read_jar(path, classes=False), other) is None


def make_compatible(pack, mod_a, mod_b, status=lambda s: None, tries=6):
    """Swaps one of two clashing mods for a version that works with the other: first a newer one of
    either, then an older one. Returns a sentence about what changed, or None."""
    ea, eb = jar_of(pack, mod_a), jar_of(pack, mod_b)
    if not ea or not eb:
        return None
    ja, jb = read_jar(ea["path"], classes=False), read_jar(eb["path"], classes=False)
    pa, pb = _project_of(pack, ea, ja), _project_of(pack, eb, jb)
    sides = []
    for entry, jar, pid, other in ((ea, ja, pa, jb), (eb, jb, pb, ja)):
        if pid:
            newer, older = _versions_around(pack, pid, entry["file"])
            sides.append((entry, pid, other, newer, older))
    plan = [(s, v) for s in sides for v in s[3][:tries]] + [(s, v) for s in sides for v in s[4][:tries]]
    if not plan:
        return None
    scratch = os.path.join(pack.folder, ".mcos-tries")
    os.makedirs(scratch, exist_ok=True)
    try:
        for (entry, pid, other, _, _), v in plan:
            name = entry.get("name") or entry["file"]
            try:
                ok = _try_version(v, other, scratch, status, name)
            except net.NetError:
                continue
            if ok:
                if entry.get("projectId") != pid:
                    pack.delete_file("mods", entry["file"])
                content.install_modrinth(pack, pid, "mods", status, title=name, version=v)
                return f"Switched {name} to version {v.get('version_number')}, which works with the other mod."
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return None


def settle_conflicts(pack, status=lambda s: None, rounds=3):
    """Before playing: any two turned-on mods whose makers say they clash get versions that don't."""
    done, tried = [], set()
    for _ in range(rounds):
        jars = [read_jar(m["path"], classes=False) for m in pack.content("mods") if not m["disabled"]]
        pair = next(((a, b) for i, a in enumerate(jars) for b in jars[i + 1:]
                     if a.ids and b.ids and (a.file, b.file) not in tried and conflict(a, b)), None)
        if not pair:
            break
        a, b = pair
        tried.add((a.file, b.file))
        fixed = make_compatible(pack, sorted(a.ids)[0], sorted(b.ids)[0], status)
        if fixed:
            done.append(fixed)
    return done


def reset_config(pack, file):
    path = os.path.realpath(os.path.join(pack.folder, file))
    if not path.startswith(os.path.realpath(pack.folder) + os.sep) or not os.path.exists(path):
        return False
    shutil.move(path, path + ".broken")
    return True
