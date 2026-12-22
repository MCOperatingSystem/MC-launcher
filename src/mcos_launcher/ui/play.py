# SPDX-License-Identifier: GPL-3.0-or-later
"""Play: hands the pack to a hidden Prism, keeps the player posted, shows Prism's window only if it
asks something, stays open behind the game, and explains crashes afterwards."""

import os
import threading
import time

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from .. import content, crash, net, paths, procs, shared, xscreen
from ..prism import Launch, Prism
from .common import button, hbox, label, message
from .stream import StreamView


DEMO_NAME = "Player"
# What Prism asks when there's no Microsoft account, and the keys that answer it
DEMO_ANSWERS = {
    "Quick Setup": ["Escape"],       # its sign-in page: skip
    "No Accounts": ["Escape"],       # "open the account manager?": no
    "Play demo?": ["Tab", "space"],  # "Play Demo" (Cancel has the focus)
    "Player name": ["Return"],       # the name it already shows
}


def answer_demo_question(screen):
    wins = screen.questions()
    if not wins:
        return True
    title = wins[-1][4]
    keys = next((k for t, k in DEMO_ANSWERS.items() if t in title), None)
    if keys is None:
        return False
    time.sleep(1.0)  # the window takes a moment to be ready for keys
    for k in keys:
        screen.press(k)
        time.sleep(0.3)
    time.sleep(1.5)
    return True


class NeedsSignIn(Exception):
    pass


class PlayBridge(QObject):
    status = pyqtSignal(str)
    question = pyqtSignal(bool)  # show / hide Prism's window
    game_window = pyqtSignal()
    finished = pyqtSignal(object)  # {"result", "problems", "fixed", "detail"}


class PlayScreen(QWidget):
    """Shown while a pack starts. done(result) when the game has closed (or didn't start)."""
    done = pyqtSignal(object)
    needs_signin = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pack = None
        self.cancel_flag = threading.Event()
        self.screen = xscreen.shared()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(60, 40, 60, 40)
        lay.setSpacing(16)
        self.title = label("", "title")
        lay.addWidget(self.title)
        self.status = label("Starting…", "subtitle")
        lay.addWidget(self.status)
        self.stack = QStackedWidget()
        self.empty = QWidget()
        self.stream = StreamView(self.screen)
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.stream)
        lay.addWidget(self.stack, 1)
        self.cancel_button = button("Cancel", self.cancel)
        lay.addWidget(hbox(None, self.cancel_button))
        self.bridge = PlayBridge()
        self.bridge.status.connect(self.status.setText)
        self.bridge.question.connect(self.on_question)
        self.bridge.game_window.connect(self.on_game_window)
        self.bridge.finished.connect(self.on_finished)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.stack.currentWidget() is not self.stream:
            self.cancel()
            return
        super().keyPressEvent(e)

    def play(self, pack, world=None, server=None, demo=False):
        self.pack = pack
        self.demo = demo
        self.cancel_flag.clear()
        self.title.setText(pack.name)
        self.status.setText("Starting…")
        self.stack.setCurrentWidget(self.empty)
        self.cancel_button.setEnabled(True)
        self.cancel_button.show()
        self.cancel_button.setFocus()
        threading.Thread(target=self._run, args=(pack, world, server, demo), daemon=True).start()

    def cancel(self):
        self.cancel_flag.set()
        self.status.setText("Stopping…")
        self.cancel_button.setEnabled(False)

    def on_question(self, show):
        if show:
            self.status.setText("Prism Launcher needs an answer. Answer it in the window below.")
            self.stack.setCurrentWidget(self.stream)
            self.stream.start()
            self.stream.setFocus()
        else:
            self.stream.stop()
            self.stack.setCurrentWidget(self.empty)
            self.status.setText("Getting Minecraft ready…")

    def on_game_window(self):
        # the launcher stays open behind the game (players took a vanishing launcher for a crash)
        self.status.setText("Minecraft is running. Close it to come back here.")
        self.cancel_button.hide()

    def on_finished(self, result):
        self.stream.stop()
        self.done.emit(result)

    # ---- in the background ----

    def _run(self, pack, world, server, demo=False):
        b = self.bridge
        try:
            result = self._play(pack, world, server, demo)
        except NeedsSignIn:
            result = {"result": "signin"}
        except Exception as e:
            result = {"result": "error", "detail": message(e)}
        b.finished.emit(result)

    def _play(self, pack, world, server, demo=False):
        b = self.bridge
        prism = Prism.find()
        if not prism:
            raise RuntimeError("Prism Launcher isn't installed, so Minecraft can't be started. "
                               "Reinstall the MC OS Launcher.")
        prism.prepare()
        account = prism.playable_account()
        if not account and not demo:
            raise NeedsSignIn()
        iid = prism.instance_id(pack.folder)
        running = prism.game_pid(iid, pack.folder) or procs.running_in(pack.folder)
        if running:
            return {"result": "running", "pid": running}
        screen = None
        if xscreen.VirtualScreen.available():
            try:
                self.screen.start()
                screen = self.screen
            except OSError:
                screen = None
        prism.stop_hidden()
        b.status.emit("Checking the pack…")
        try:
            content.ensure_keybinds(pack)
        except Exception:
            pass  # offline: the keybind mods come next time
        try:
            content.ensure_iris(pack, b.status.emit)
        except Exception:
            pass  # offline, or no Iris for this Minecraft yet: plays without shaders
        try:
            crash.settle_conflicts(pack, b.status.emit)
        except Exception:
            pass  # the crash helper deals with it if the game won't start
        try:
            shared.link_folders(pack)
            shared.keybinds_in(pack)
            shared.fullscreen_by_default(pack)
            shared.resource_packs_on(pack)
        except OSError:
            pass  # never a reason not to play
        spec = pack.spec()
        if account:
            spec["account"] = account["id"]
        if screen is not None:
            spec["wrapper"] = paths.libexec("game-env")
        prism.write_instance(spec)
        args = ["--launch", iid]
        if not account:
            args += ["--offline", DEMO_NAME]
        if world:
            args += ["--world", world]
        if server:
            args += ["--server", server]
        b.status.emit("Getting Minecraft ready…")
        launch = Launch(prism, iid, pack.folder, args, screen)

        def question():
            if not account and screen is not None and answer_demo_question(screen):
                return  # Prism's questions about playing without an account: answered for the player
            b.question.emit(True)
            while not self.cancel_flag.is_set():
                time.sleep(0.5)
                if screen is None or not screen.questions():
                    break
                if prism.game_pid(iid, pack.folder):
                    break
            b.question.emit(False)

        outcome = launch.wait_for_game(status=b.status.emit, question=question, cancelled=self.cancel_flag.is_set)
        if outcome == "cancelled":
            return {"result": "cancelled"}
        if outcome in ("failed", "stuck"):
            logs = crash.collect_logs(pack, launch.started, prism)
            problems = crash.diagnose(pack, logs, did_not_start=True)
            return self._after_crash(pack, problems, launch.detail, outcome)
        b.status.emit("Minecraft is starting…")
        launch.wait_for_window()
        b.game_window.emit()
        launch.wait_for_exit()
        pack.played(time.time() - launch.started)
        try:
            shared.keybinds_out(pack)
        except OSError:
            pass
        # Prism quits by itself after the game; anything left over would take the next launch
        time.sleep(3)
        prism.stop_hidden()
        logs = crash.collect_logs(pack, launch.started, prism)
        if not crash.crashed(logs):
            return {"result": "ok"}
        problems = crash.diagnose(pack, logs)
        return self._after_crash(pack, problems, None, "crashed")

    def _after_crash(self, pack, problems, detail, outcome):
        fixed = []
        for p in problems:
            try:
                done = crash.automatic_fix(pack, p, self.bridge.status.emit)
            except (net.NetError, content.InstallError, OSError):
                done = None
            if done:
                fixed.append(done)
        return {"result": outcome, "problems": problems, "fixed": fixed, "detail": detail}


class CrashScreen(QWidget):
    """What went wrong, what was fixed already, and buttons for the rest."""
    play_again = pyqtSignal()
    back = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(60, 40, 60, 40)
        lay.setSpacing(14)
        self.title = label("", "title")
        lay.addWidget(self.title)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setSpacing(12)
        scroll.setWidget(self.body)
        lay.addWidget(scroll, 1)
        self.again = button("Play again", self.play_again.emit, "primary")
        self.open_log = button("Open the game's log", self._open_log)
        lay.addWidget(hbox(self.again, self.open_log, button("Back", self.back.emit), None))

    def show_result(self, pack, result):
        self.pack = pack
        while self.body_lay.count():
            w = self.body_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        kind = result.get("result")
        self.title.setText("Minecraft didn't start" if kind in ("failed", "stuck") else "Minecraft crashed")
        fixed = result.get("fixed") or []
        problems = result.get("problems") or []
        if fixed:
            self.body_lay.addWidget(label("Fixed already: " + " ".join(fixed) + " Press Play again.", "subtitle"))
        for p in problems:
            box = QWidget()
            box.setStyleSheet("background: #1c1f24; border-radius: 12px;")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(18, 14, 18, 14)
            t = label(p.title())
            t.setStyleSheet("font-size: 21px; font-weight: 700; background: transparent;")
            bl.addWidget(t)
            e = label(p.explanation(), "dim")
            e.setStyleSheet("background: transparent;")
            bl.addWidget(e)
            if getattr(p, "log", None):
                lg = label("What the game said:\n" + p.log, "dim")
                lg.setStyleSheet("background: #121418; border-radius: 8px; padding: 10px; "
                                 "font-family: monospace; font-size: 14px;")
                lg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                bl.addWidget(lg)
            actions = []
            mod = p.mod if p.kind in ("mod_crashed", "wrong_minecraft", "incompatible", "other_version",
                                      "missing_mod", "java_too_old") else None
            offers = []
            if mod and crash.jar_of(pack, mod):
                offers.append((mod, p.mod_name or mod))
            if p.kind == "incompatible" and p.other and crash.jar_of(pack, p.other):
                offers.append((p.other, p.other_name or p.other))
            for mod_id, name in offers:
                # a mod others need goes off only together with them
                needing = crash.needs_it(pack, mod_id)
                ids = [mod_id] + [i for i, _ in needing]
                text = f"Turn off {name}" if not needing else \
                    f"Turn off {name} and {', '.join(n for _, n in needing)}"
                actions.append(button(text, lambda _=False, m=ids, b=box: self.turn_off(m, b)))
            if p.kind == "broken_config" and p.file:
                actions.append(button("Reset this settings file", lambda _=False, f=p.file, b=box: self.reset(f, b)))
            if actions:
                bl.addWidget(hbox(*actions, None))
            self.body_lay.addWidget(box)
        if kind in ("failed", "stuck") and result.get("detail") and not problems:
            self.body_lay.addWidget(label(result["detail"], "dim"))
        if kind == "stuck":
            self.body_lay.addWidget(label("Prism Launcher stopped answering. Check the internet connection and "
                                          "press Play again.", "subtitle"))
        self.body_lay.addStretch()
        self.again.setFocus()

    def _open_log(self):
        from .pack import open_folder
        latest = os.path.join(self.pack.folder, "logs", "latest.log")
        open_folder(latest if os.path.exists(latest) else self.pack.folder)

    def turn_off(self, mods, box):
        names = [n for n in (crash.turn_off(self.pack, m) for m in mods) if n]
        box.layout().addWidget(label(f"{' and '.join(names)} {'is' if len(names) == 1 else 'are'} turned off. "
                                     "Turn them back on in the pack's Mods." if names
                                     else "That mod wasn't found.", "dim"))

    def reset(self, file, box):
        ok = crash.reset_config(self.pack, file)
        box.layout().addWidget(label("Reset. The mod makes a new one with its default settings." if ok
                                     else "That file wasn't found.", "dim"))
