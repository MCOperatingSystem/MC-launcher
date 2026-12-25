# SPDX-License-Identifier: GPL-3.0-or-later
"""Looking at and stopping processes (Linux /proc)."""

import os
import signal
import time


def all_pids():
    try:
        return [int(p) for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return []


def cmdline(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
    except OSError:
        return []


def environ(pid):
    try:
        with open(f"/proc/{pid}/environ", "rb") as f:
            return [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
    except OSError:
        return []


def cwd(pid):
    try:
        return os.path.realpath(os.readlink(f"/proc/{pid}/cwd"))
    except OSError:
        return None


def parent(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return int(f.read().rsplit(")", 1)[1].split()[1])
    except (OSError, IndexError, ValueError):
        return -1


def zombie(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] == "Z"
    except (OSError, IndexError):
        return True


def write_bytes(pid):
    """How much a process has written to the disk so far (None when it can't be read)."""
    try:
        with open(f"/proc/{pid}/io") as f:
            for line in f:
                if line.startswith("write_bytes:"):
                    return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return None


def alive(pid):
    return pid > 0 and os.path.exists(f"/proc/{pid}") and not zombie(pid)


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
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass


def is_game(pid):
    args = cmdline(pid)
    for a in args:
        if "org.prismlauncher.EntryPoint" in a or "net.minecraft.client" in a:
            return True
    return len(args) > 1 and (args[0].endswith("/java") or args[0] == "java")


def running_in(folder):
    """A game (Java) process whose working folder is in `folder`."""
    try:
        real = os.path.realpath(folder)
    except OSError:
        return None
    for p in all_pids():
        c = cwd(p)
        if c and (c == real or c.startswith(real + os.sep)) and is_game(p) and not zombie(p):
            return p
    return None
