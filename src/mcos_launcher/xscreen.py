# SPDX-License-Identifier: GPL-3.0-or-later
"""A virtual screen (Xvfb) for Prism Launcher's windows.

Prism runs on it, out of sight. When Prism has something to show the player (the Microsoft sign-in,
a question while starting the game), the launcher shows this screen inside its own window and passes
the mouse and keyboard through, so Prism's own window is never opened on the real screen."""

import os
import shutil
import subprocess
import threading

try:
    from Xlib import X, XK, display as xdisplay, error as xerror
    from Xlib.ext import xtest
except ImportError:  # python3-xlib missing: Prism runs offscreen instead
    xdisplay = None

WIDTH, HEIGHT = 1280, 800
PROGRESS_TITLES = ("Please wait...",)


class VirtualScreen:
    def __init__(self):
        self.proc = None
        self.name = None
        self._local = threading.local()  # one X connection per thread (Xlib isn't thread safe)
        self._lock = threading.Lock()

    @staticmethod
    def available():
        return xdisplay is not None and shutil.which("Xvfb") is not None

    def start(self):
        with self._lock:
            if self.proc and self.proc.poll() is None:
                return self.name
            r, w = os.pipe()
            self.proc = subprocess.Popen(
                ["Xvfb", "-displayfd", str(w), "-screen", "0", f"{WIDTH}x{HEIGHT}x24",
                 "-nolisten", "tcp", "-noreset"],
                pass_fds=(w,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True)
            os.close(w)
            number = b""
            with os.fdopen(r, "rb") as f:
                while not number.endswith(b"\n"):
                    c = f.read(1)
                    if not c:
                        break
                    number += c
            if not number.strip():
                self.proc.kill()
                self.proc = None
                raise OSError("The virtual screen (Xvfb) didn't start")
            self.name = ":" + number.decode().strip()
            self._local = threading.local()
            return self.name

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        with self._lock:
            self._local = threading.local()
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(3)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
            self.proc = None

    # ---- looking ----

    def _display(self):
        d = getattr(self._local, "d", None)
        if d is None or getattr(self._local, "name", None) != self.name:
            d = self._local.d = xdisplay.Display(self.name)
            self._local.name = self.name
        return d

    def windows(self):
        """Prism's visible windows: [(x, y, w, h, title)], bottom to top."""
        if not self.running():
            return []
        out = []
        try:
            d = self._display()
            for w in d.screen().root.query_tree().children:
                try:
                    if w.get_attributes().map_state != X.IsViewable:
                        continue
                    g = w.get_geometry()
                    if g.width < 20 or g.height < 20:
                        continue
                    title = w.get_wm_name() or ""
                    if isinstance(title, bytes):
                        title = title.decode("utf-8", "replace")
                    out.append((g.x, g.y, g.width, g.height, title))
                except xerror.XError:
                    continue
        except Exception:
            self._local.d = None
        return out

    def questions(self):
        """Windows that aren't just a progress box: Prism wants an answer."""
        return [w for w in self.windows() if w[4] not in PROGRESS_TITLES]

    def area(self):
        """The top window (what Prism wants the player to look at), or None."""
        wins = self.windows()
        if not wins:
            return None
        x, y, w, h, _ = wins[-1]
        x0, y0 = max(0, x), max(0, y)
        return (x0, y0, min(WIDTH, x + w) - x0, min(HEIGHT, y + h) - y0)

    def grab(self, x, y, w, h):
        """Pixels of a part of the screen: (bytes in BGRX order, width, height)."""
        d = self._display()
        img = d.screen().root.get_image(x, y, w, h, X.ZPixmap, 0xFFFFFFFF)
        return img.data, w, h

    # ---- mouse and keyboard ----

    def move(self, x, y):
        d = self._display()
        xtest.fake_input(d, X.MotionNotify, x=int(x), y=int(y))
        d.sync()

    def button(self, number, down):
        d = self._display()
        xtest.fake_input(d, X.ButtonPress if down else X.ButtonRelease, number)
        d.sync()

    def scroll(self, up, times=1):
        for _ in range(times):
            self.button(4 if up else 5, True)
            self.button(4 if up else 5, False)

    def key(self, keysym, down):
        d = self._display()
        code = d.keysym_to_keycode(keysym)
        if not code:
            return
        xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, code)
        d.sync()

    def press(self, name):
        """Presses and lets go of one key, by its X name ("space", "Return")."""
        keysym = XK.string_to_keysym(name)
        self.key(keysym, True)
        self.key(keysym, False)

    def type_text(self, text):
        d = self._display()
        shift = d.keysym_to_keycode(XK.string_to_keysym("Shift_L"))
        for ch in text:
            sym = XK.string_to_keysym(ch) or ord(ch)
            code = d.keysym_to_keycode(sym)
            if not code:
                continue
            upper = d.keycode_to_keysym(code, 0) != sym
            if upper:
                xtest.fake_input(d, X.KeyPress, shift)
            xtest.fake_input(d, X.KeyPress, code)
            xtest.fake_input(d, X.KeyRelease, code)
            if upper:
                xtest.fake_input(d, X.KeyRelease, shift)
        d.sync()


SPECIAL_KEYS = {
    # Qt key code -> X keysym name
    0x01000000: "Escape", 0x01000001: "Tab", 0x01000003: "BackSpace", 0x01000004: "Return",
    0x01000005: "KP_Enter", 0x01000007: "Delete", 0x01000010: "Home", 0x01000011: "End",
    0x01000012: "Left", 0x01000013: "Up", 0x01000014: "Right", 0x01000015: "Down",
    0x01000016: "Prior", 0x01000017: "Next", 0x01000020: "Shift_L", 0x01000021: "Control_L",
    0x01000023: "Alt_L", 0x20: "space",
}


def keysym_for(qt_key, text):
    """The X keysym for a Qt key event, or None."""
    if qt_key in SPECIAL_KEYS:
        return XK.string_to_keysym(SPECIAL_KEYS[qt_key])
    if text and len(text) == 1 and text.isprintable():
        return XK.string_to_keysym(text) or ord(text)
    return None


_shared = None


def shared():
    """The launcher's one virtual screen (started when first needed)."""
    global _shared
    if _shared is None:
        _shared = VirtualScreen()
    return _shared
