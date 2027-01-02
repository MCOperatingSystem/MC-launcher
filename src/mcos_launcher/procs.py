# SPDX-License-Identifier: GPL-3.0-or-later
"""Looking at and stopping processes (Linux /proc; psutil on Windows and Mac)."""

import os
import signal
import time

from .osdep import KILL, LINUX, MAC

if not LINUX:
    import psutil


def all_pids():
    if not LINUX:
        return psutil.pids()
    try:
        return [int(p) for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return []


def cmdline(pid):
    if not LINUX:
        try:
            return psutil.Process(pid).cmdline()
        except (psutil.Error, OSError):
            return []
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
    except OSError:
        return []


def environ(pid):
    if not LINUX:
        try:
            return [f"{k}={v}" for k, v in psutil.Process(pid).environ().items()]
        except (psutil.Error, OSError):
            return []
    try:
        with open(f"/proc/{pid}/environ", "rb") as f:
            return [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
    except OSError:
        return []


def cwd(pid):
    if not LINUX:
        try:
            return os.path.realpath(psutil.Process(pid).cwd())
        except (psutil.Error, OSError):
            return None
    try:
        return os.path.realpath(os.readlink(f"/proc/{pid}/cwd"))
    except OSError:
        return None


def parent(pid):
    if not LINUX:
        try:
            return psutil.Process(pid).ppid()
        except (psutil.Error, OSError):
            return -1
    try:
        with open(f"/proc/{pid}/stat") as f:
            return int(f.read().rsplit(")", 1)[1].split()[1])
    except (OSError, IndexError, ValueError):
        return -1


def zombie(pid):
    if not LINUX:
        try:
            return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
        except (psutil.Error, OSError):
            return True
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] == "Z"
    except (OSError, IndexError):
        return True


def write_bytes(pid):
    """How much a process has written to the disk so far (None when it can't be read)."""
    if MAC:
        return None  # a Mac doesn't tell
    if not LINUX:
        try:
            return psutil.Process(pid).io_counters().write_bytes
        except (psutil.Error, OSError):
            return None
    try:
        with open(f"/proc/{pid}/io") as f:
            for line in f:
                if line.startswith("write_bytes:"):
                    return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return None


def out_of_memory_kills():
    """How many programs Linux has killed since the computer started because the memory ran out."""
    try:
        with open("/proc/vmstat") as f:
            return next((int(line.split()[1]) for line in f if line.startswith("oom_kill ")), 0)
    except (OSError, ValueError):
        return 0


def alive(pid):
    return pid > 0 and (not LINUX or os.path.exists(f"/proc/{pid}")) and not zombie(pid)


def descendants(pid):
    kids = {}
    for p in all_pids():
        kids.setdefault(parent(p), []).append(p)
    out, todo = [], [pid]
    while todo:
        for k in kids.get(todo.pop(), []):
            out.append(k)
            todo.append(k)
    return out


def stop_tree(pid, wait=3.0):
    """Stops a process and everything it started; kills what's left after `wait` seconds."""
    if pid is None or pid <= 0:
        return
    tree = descendants(pid) + [pid]
    for p in tree:
        try:
            os.kill(p, signal.SIGTERM)
        except OSError:
            pass
    until = time.time() + wait
    while time.time() < until and any(alive(p) for p in tree):
        time.sleep(0.1)
    for p in tree:
        if alive(p):
            try:
                os.kill(p, KILL)
            except OSError:
                pass


def is_wrapper(args):
    """libexec/game-env, which waits for the game with the game's whole command in its own."""
    return bool(args) and os.path.basename(args[0]) in ("sh", "dash", "bash")


def is_game(pid):
    args = cmdline(pid)
    if is_wrapper(args):
        return False
    for a in args:
        if "org.prismlauncher.EntryPoint" in a or "net.minecraft.client" in a:
            return True
    program = os.path.basename(args[0].replace("\\", "/")).lower() if args else ""
    return len(args) > 1 and program in ("java", "java.exe", "javaw.exe")


def running_in(folder):
    """A game (Java) process whose working folder is in `folder`."""
    try:
        real = os.path.normcase(os.path.realpath(folder))
    except OSError:
        return None
    for p in all_pids():
        if not LINUX and not is_game(p):
            continue  # (asking for the folder of every process is slow there)
        c = os.path.normcase(cwd(p) or "")
        if c and (c == real or c.startswith(real + os.sep)) and is_game(p) and not zombie(p):
            return p
    return None
