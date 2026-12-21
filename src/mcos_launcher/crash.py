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

from . import content, modrinth, net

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
    def __init__(self, file, path, ids, names, packages):
        self.file, self.path, self.ids, self.names, self.packages = file, path, ids, names, packages


def read_jar(path):
    ids, names, packages = set(), [], set()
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
                    else:
                        name = data.get("name")
                    if data.get("id"):
                        ids.add(data["id"].lower())
                    if name:
                        names.append(name)
            for meta in ("META-INF/mods.toml", "META-INF/neoforge.mods.toml"):
                if meta in z.namelist():
                    text = z.read(meta).decode("utf-8", "replace")
                    ids.update(i.lower() for i in re.findall(r'modId\s*=\s*"([^"]+)"', text))
                    names += re.findall(r'displayName\s*=\s*"([^"]+)"', text)
            for n in z.namelist():
                if n.endswith(".class") and "/" in n and not n.startswith("META-INF"):
                    packages.add(".".join(n.split("/")[:-1]))
    except (zipfile.BadZipFile, OSError, KeyError):
        pass
    return ModJar(os.path.basename(path), path, ids, names, packages)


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


def collect_logs(pack, started, prism=None):
    """The run's crash report, latest.log and Prism's log, as text."""
    out = {"crash": None, "latest": None, "prism": None}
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


def crashed(logs):
    """The game ended by a crash, not by the player closing it."""
    from .prism import CRASHED, WINDOW_OPEN
    text = (logs.get("crash") or "") + (logs.get("latest") or "")
    if logs.get("crash") or CRASHED.search(text):
        return True
    if PRISM_GAME_FAILED.search(logs.get("prism") or ""):
        return True
    # it never got as far as opening its window, and the log says something went wrong
    latest = logs.get("latest") or ""
    return bool(latest) and not WINDOW_OPEN.search(latest) and error_lines({"latest": latest}) is not None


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
        add(Problem("unknown", detail=d.group(1) if d else None))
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


def total_memory_mb():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    return 8192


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
                return None
    if k == "out_of_memory":
        total = total_memory_mb()
        current = pack.memory or 2048
        new = min(current + 2048, max(2048, int(total * 0.6)))
        if new > current:
            pack.set(memory=new)
            return f"Gave Minecraft more memory ({new // 1024} GB)."
    if k == "too_much_memory" and pack.memory:
        new = max(1024, min(pack.memory - 1024, int(total_memory_mb() * 0.4)))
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


def reset_config(pack, file):
    path = os.path.realpath(os.path.join(pack.folder, file))
    if not path.startswith(os.path.realpath(pack.folder) + os.sep) or not os.path.exists(path):
        return False
    shutil.move(path, path + ".broken")
    return True
