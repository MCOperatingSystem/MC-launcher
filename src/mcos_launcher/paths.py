# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the launcher keeps things."""

import os
import sys

APP = os.path.dirname(os.path.abspath(__file__))
# data/ next to src/ when run from the code, /usr/share/mcos-launcher when installed
DATA = next((d for d in (os.environ.get("MCOS_LAUNCHER_DATA"),
                         os.path.join(getattr(sys, "_MEIPASS", APP), "data"),  # Windows and Mac
                         os.path.join(os.path.dirname(os.path.dirname(APP)), "data"),
                         os.path.join(APP, "..", "..", "..", "share", "mcos-launcher"),
                         "/usr/share/mcos-launcher")
             if d and os.path.isfile(os.path.join(d, "packs.json"))),
            "/usr/share/mcos-launcher")
# helper programs (the game wrapper, the browser hand-off): libexec/ next to src/, or installed
LIBEXEC = next((d for d in (os.environ.get("MCOS_LAUNCHER_LIBEXEC"),
                            os.path.join(os.path.dirname(os.path.dirname(APP)), "libexec"),
                            os.path.dirname(APP),
                            "/usr/lib/mcos-launcher")
                if d and os.path.isfile(os.path.join(d, "game-env"))),
               "/usr/lib/mcos-launcher")


def data_home():
    return os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")


def root():
    """The launcher's folder (the old launcher used the same one, so packs carry over)."""
    return os.environ.get("MCOS_LAUNCHER_HOME") or os.path.join(data_home(), "mcos-launcher")


def instances():
    return os.path.join(root(), "instances")


def settings_file():
    return os.path.join(root(), "mcos-launcher.json")


def cache():
    return os.path.join(root(), "cache")


def updater_home():
    return os.path.join(root(), "minecraft-updater")


def updater_script():
    """What MC OS's mcos-minecraft-updater service runs (it reads this path)."""
    return os.path.join(data_home(), "mcos", "minecraft-updater", "run")


def update_providers():
    """MC-OS Update's provider scripts."""
    return os.path.join(data_home(), "mcos-update", "providers")


def runtime():
    base = os.environ.get("XDG_RUNTIME_DIR") or os.path.join(root(), "run")
    path = os.path.join(base, "mcos-launcher")
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def data(name):
    return os.path.join(DATA, name)


def libexec(name):
    return os.path.join(LIBEXEC, name)


def python():
    return sys.executable or "/usr/bin/python3"
