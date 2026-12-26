# SPDX-License-Identifier: GPL-3.0-or-later
"""Prism Launcher's own windows on Windows and Mac, where there's no virtual screen to hide them on.
While the player signs in (once) or starts the demo, they're really open. On Windows the launcher
presses the buttons that need no thinking; on a Mac no program may do that without a permission, so
there the player does. It answers the same questions as xscreen.VirtualScreen."""

import ctypes
import os
import time

from . import procs
from .osdep import LINUX, WINDOWS

PROGRESS_TITLES = ("Please wait...",)
KEYS = {"space": 0x20, "Return": 0x0D, "Escape": 0x1B, "Tab": 0x09}
WM_KEYDOWN, WM_KEYUP = 0x100, 0x101


class PrismWindows:
    name = None

    @staticmethod
    def available():
        return not LINUX

    def start(self):
        pass

    def stop(self):
        pass

    def running(self):
        return True

    def _found(self):
        """[(handle, x, y, w, h, title)], the one on top last."""
        if not WINDOWS:
            # a Mac doesn't say which windows are open: Prism running is all there is to know
            for pid in procs.descendants(os.getpid()):
                if os.path.basename((procs.cmdline(pid) or [""])[0]) == "prismlauncher":
                    return [(0, 0, 0, 800, 600, "")]
            return []
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        out = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def look(hwnd, _):
            if not user32.IsWindowVisible(hwnd):
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            command = procs.cmdline(pid.value)
            if not command or os.path.basename(command[0]).lower() != "prismlauncher.exe":
                return True
            r = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            text = ctypes.create_unicode_buffer(300)
            user32.GetWindowTextW(hwnd, text, 300)
            if r.right - r.left >= 20 and r.bottom - r.top >= 20:
                out.append((hwnd, r.left, r.top, r.right - r.left, r.bottom - r.top, text.value))
            return True

        user32.EnumWindows(look, 0)
        return out[::-1]

    def windows(self):
        return [w[1:] for w in self._found()]

    def questions(self):
        return [w for w in self.windows() if w[4] not in PROGRESS_TITLES]

    def press(self, name):
        """Presses and lets go of one key in Prism's window on top, and nowhere else."""
        found = self._found()
        if not found or not WINDOWS:
            return
        post = ctypes.windll.user32.PostMessageW
        code = KEYS[name]
        scan = ctypes.windll.user32.MapVirtualKeyW(code, 0) << 16
        post(ctypes.c_void_p(found[-1][0]), WM_KEYDOWN, code, scan | 1)
        time.sleep(0.05)
        post(ctypes.c_void_p(found[-1][0]), WM_KEYUP, code, ctypes.c_ssize_t(scan | 0xC0000001))
