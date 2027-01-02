# SPDX-License-Identifier: GPL-3.0-or-later
"""Play: hands the pack to a hidden Prism, keeps the player posted, shows Prism's window only if it
asks something, goes back to the launcher once the game is open (packs can run at the same time,
the same pack twice too), and explains crashes afterwards."""

import os
import re
import threading
import time

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QProgressBar, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from .. import content, crash, net, osdep, paths, procs, shared, winscreen, xscreen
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
    done = pyqtSignal(object)  # result (with "pack") when a game has closed, or didn't start
    started = pyqtSignal(object)  # the pack whose game window is open: the launcher is free again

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
        self.bridge = None  # the launch being started; games already open have their own
        self.bridges = set()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.stack.currentWidget() is not self.stream:
            self.cancel()
            return
        super().keyPressEvent(e)

    def play(self, pack, world=None, server=None, demo=False):
        self.pack = pack
        self.demo = demo
        self.cancel_flag = threading.Event()
        self.title.setText(pack.name)
        self.status.setText("Starting…")
        self.stack.setCurrentWidget(self.empty)
        self.cancel_button.setEnabled(True)
        self.cancel_button.setFocus()
        b = PlayBridge()
        self.bridge = b
        self.bridges.add(b)
        b.status.connect(lambda text: b is self.bridge and self.status.setText(text))
        b.question.connect(lambda show: b is self.bridge and self.on_question(show))
        b.game_window.connect(lambda: self.on_game_window(b, pack))
        b.finished.connect(lambda result: self.on_finished(b, pack, result))
        threading.Thread(target=self._run, args=(b, self.cancel_flag, pack, world, server, demo),
                         daemon=True).start()

    def cancel(self):
        if self.bridge is None:
            return
        self.cancel_flag.set()
        self.status.setText("Stopping…")
        self.cancel_button.setEnabled(False)

    def on_question(self, show):
        if show and not osdep.LINUX:
            self.status.setText("Prism Launcher needs an answer. Answer it in its own window.")
        elif show:
            self.status.setText("Prism Launcher needs an answer. Answer it in the window below.")
            self.stack.setCurrentWidget(self.stream)
            self.stream.start()
            self.stream.setFocus()
        else:
            self.stream.stop()
            self.stack.setCurrentWidget(self.empty)
            self.status.setText("Getting Minecraft ready…")

    def on_game_window(self, b, pack):
        # the game is open: the launcher goes back to normal, this game is watched in the background
        if b is self.bridge:
            self.bridge = None
            self.stream.stop()
            self.started.emit(pack)

    def on_finished(self, b, pack, result):
        self.bridges.discard(b)
        starting = b is self.bridge  # it ended before its window opened (failed, cancelled...)
        if starting:
            self.bridge = None
            self.stream.stop()
        self.done.emit(dict(result, pack=pack, starting=starting))

    # ---- in the background ----

    def _run(self, b, cancel_flag, pack, world, server, demo=False):
        try:
            result = self._play(b, cancel_flag, pack, world, server, demo)
        except NeedsSignIn:
            result = {"result": "signin"}
        except Exception as e:
            result = {"result": "error", "detail": message(e)}
        b.finished.emit(result)

    def _play(self, b, cancel_flag, pack, world, server, demo=False):
        prism = Prism.find()
        if not prism:
            raise RuntimeError("Prism Launcher isn't installed, so Minecraft can't be started. "
                               "Reinstall the MC OS Launcher.")
        prism.prepare()
        account = prism.playable_account()
        if not account and not demo:
            raise NeedsSignIn()
        # already running: this start is a second copy, as its own Prism instance
        iid = prism.free_instance_id(pack.folder)
        again = iid != prism.instance_id(pack.folder) or procs.running_in(pack.folder) is not None
        screen = None
        if xscreen.VirtualScreen.available():
            try:
                self.screen.start()
                screen = self.screen
            except OSError:
                screen = None
        elif demo and winscreen.PrismWindows.available():
            screen = winscreen.PrismWindows()  # it asks a few things before the demo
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
            shared.playing(pack)
        except OSError:
            pass  # never a reason not to play
        spec = pack.spec()
        if account:
            spec["account"] = account["id"]
        if screen is not None and osdep.LINUX:
            spec["wrapper"] = paths.libexec("game-env")
        prism.write_instance(spec, iid)
        args = ["--launch", iid]
        if not account:
            args += ["--offline", DEMO_NAME]
        if world:
            args += ["--world", world]
        if server:
            args += ["--server", server]
        b.status.emit("Getting Minecraft ready…")
        launch = Launch(prism, iid, pack.folder, args, screen, shared_folder=again)

        def question():
            if not account and screen is not None and answer_demo_question(screen):
                return  # Prism's questions about playing without an account: answered for the player
            b.question.emit(True)
            while not cancel_flag.is_set():
                time.sleep(0.5)
                if screen is None or not screen.questions():
                    break
                if prism.game_pid(iid, pack.folder):
                    break
            b.question.emit(False)

        outcome = launch.wait_for_game(status=b.status.emit, question=question, cancelled=cancel_flag.is_set)
        if outcome == "stuck" and screen is None and winscreen.PrismWindows.available():
            # Prism waits on a question nobody sees, like a sign-in that ran out: again, with its window open
            screen = winscreen.PrismWindows()
            launch = Launch(prism, iid, pack.folder, args, screen, shared_folder=again)
            outcome = launch.wait_for_game(status=b.status.emit, question=question, cancelled=cancel_flag.is_set)
        if outcome == "cancelled":
            return {"result": "cancelled"}
        if outcome in ("failed", "stuck"):
            logs = crash.collect_logs(pack, launch.started, prism)
            problems = crash.diagnose(pack, logs, did_not_start=True)
            return self._after_crash(pack, problems, launch.detail, outcome, b.status.emit)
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
        logs = crash.collect_logs(pack, launch.started, prism, launch.ending())
        if not crash.crashed(logs):
            return {"result": "ok"}
        problems = crash.diagnose(pack, logs)
        return self._after_crash(pack, problems, None, "crashed", b.status.emit)

    def _after_crash(self, pack, problems, detail, outcome, status):
        fixed = []
        for p in problems:
            try:
                done = crash.automatic_fix(pack, p, status)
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
        self.hunt_button = button("Try to fix the pack automatically", self.start_hunt)
        self.hunt_button.setToolTip("Starts the pack again and again with half of its mods until the one that "
                                    "crashes it is found, then turns it off. Takes a while.")
        self.back_button = button("Back", self.back.emit)
        lay.addWidget(hbox(self.again, self.hunt_button, self.open_log, self.back_button, None))
        self.hunt_stop = threading.Event()
        self.hunting = False

    def show_result(self, pack, result):
        self.pack = pack
        self.hunt_button.setVisible(any(not m["disabled"] for m in pack.content("mods")))
        self.hunt_button.setText("Try to fix the pack automatically")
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

    # ---- finding the broken mod by halving ----

    def start_hunt(self):
        if self.hunting:
            self.hunt_stop.set()
            self.hunt_button.setText("Stopping…")
            return
        from .common import run_job
        from .. import modhunt
        self.hunting = True
        self.hunt_stop.clear()
        self.hunt_button.setText("Stop the search")
        for b in (self.again, self.back_button):
            b.setEnabled(False)
        box = QWidget()
        box.setStyleSheet("background: #1c1f24; border-radius: 12px;")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(18, 14, 18, 14)
        head = label("Looking for the broken mod")
        head.setStyleSheet("font-size: 21px; font-weight: 700; background: transparent;")
        bl.addWidget(head)
        bl.addWidget(label(("The pack starts in the background with" if osdep.LINUX else
                            "Minecraft opens and closes by itself, with") + " half of its mods, then half of the half "
                           "that crashed, and so on. Mods always start with the mods they need. Each start can "
                           "take a few minutes.", "dim"))
        bar = QProgressBar()
        bar.setTextVisible(False)
        bar.setFixedHeight(12)
        bl.addWidget(bar)
        status = label("Getting ready…", "subtitle")
        bl.addWidget(status)
        self.body_lay.insertWidget(0, box)
        pack = self.pack

        def show_status(text):
            m = re.search(r"\s*\((\d+)/(\d+)\)", text)
            if m:
                bar.setRange(0, int(m.group(2)))
                bar.setValue(int(m.group(1)) - 1)
                text = text[:m.start()] + text[m.end():]
            status.setText(text)

        def work(report):
            test = modhunt.smoke_test(pack, self.hunt_stop.is_set)
            return modhunt.hunt(pack, test, report, self.hunt_stop.is_set)

        def finish(text):
            self.hunting = False
            self.hunt_button.setText("Try to fix the pack automatically")
            for b in (self.again, self.back_button):
                b.setEnabled(True)
            bar.hide()
            status.setText(text)

        def done(r):
            if r.get("culprit"):
                name = " and ".join(r["culprit"])
                text = f"Found it: {name}. It's turned off now"
                text += (f", with {', '.join(r['off'])}, which can't run without it." if r["off"] else ".")
                text += (" The pack starts without it. Press Play again." if r.get("confirmed") else
                         " The pack still crashed without it, so another mod may be broken too: search again.")
                finish(text + f" ({r['tests']} test starts)")
                self.hunt_button.setVisible(False)
            else:
                finish(r["result"])

        run_job(work, done, lambda e: finish(message(e)), show_status)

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
