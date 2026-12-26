# SPDX-License-Identifier: GPL-3.0-or-later
"""What Windows and Mac do differently from Linux: folders, links between folders, opening things."""

import os
import subprocess
import sys

WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
LINUX = not WINDOWS and not MAC
KILL = 15 if WINDOWS else 9  # Windows ends a program at once either way


# ---- links to folders ----
# On Windows a "junction": unlike a symbolic link, it needs no administrator.

def link(target, path):
    if WINDOWS:
        import _winapi
        _winapi.CreateJunction(os.path.abspath(target), path)
    else:
        os.symlink(target, path)


def is_link(path):
    return os.path.islink(path) or (WINDOWS and os.path.isjunction(path))


def links_to(path, target):
    return is_link(path) and same_path(path, target)


def same_path(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


# ---- folders ----

def app_data():
    """Where programs like Prism Launcher keep their data (not on Linux)."""
    if WINDOWS:
        return os.environ.get("APPDATA") or os.path.expanduser("~/AppData/Roaming")
    return os.path.expanduser("~/Library/Application Support")


def pictures_dir():
    from PyQt6.QtCore import QStandardPaths
    return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)


# ---- opening ----

def open_thing(target):
    """A folder, a file or a web page, in whatever the computer uses for it."""
    if WINDOWS:
        os.startfile(target)
    else:
        env = {k: v for k, v in os.environ.items() if not k.startswith("MCOS_")}
        subprocess.Popen(["open" if MAC else "xdg-open", target], env=env, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


# ---- one at a time ----

def lock(file):
    """Holds an open file for this process alone; OSError when another process has it."""
    if WINDOWS:
        import msvcrt
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


def total_memory_mb():
    try:
        if LINUX:
            with open("/proc/meminfo") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        return int(line.split()[1]) // 1024
        else:
            import psutil
            return psutil.virtual_memory().total >> 20
    except OSError:
        pass
    return 8192


# ---- Prism Launcher ----

def prism_program():
    """The Prism Launcher that came with the Windows or Mac version of this launcher."""
    here = os.path.join(getattr(sys, "_MEIPASS", ""), "prism")
    if WINDOWS:
        return os.path.join(here, "prismlauncher.exe")
    # on a Mac it's a program of its own, in a .zip that is unpacked once
    archive = os.path.join(here, "prism-mac.zip")
    if not os.path.isfile(archive):
        return ""
    from . import net, paths
    folder = os.path.join(paths.root(), "prism")
    program = os.path.join(folder, "Prism Launcher.app", "Contents", "MacOS", "prismlauncher")
    stamp = os.path.join(folder, "from")
    mark = f"{os.path.getsize(archive)} {int(os.path.getmtime(archive))}"
    try:
        with open(stamp, encoding="utf-8") as f:
            if f.read() == mark and os.path.isfile(program):
                return program
    except OSError:
        pass
    net.rmtree(folder)
    os.makedirs(folder, exist_ok=True)
    subprocess.run(["ditto", "-x", "-k", archive, folder], check=True)
    with open(stamp, "w", encoding="utf-8") as f:
        f.write(mark)
    return program
