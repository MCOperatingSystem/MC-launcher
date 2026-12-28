# SPDX-License-Identifier: GPL-3.0-or-later
"""The launcher's window: fullscreen, one screen at a time, mouse and keyboard (arrows, Enter, Esc)."""

import base64
import os
import sys
import time
import traceback

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PyQt6.QtWidgets import (QAbstractSpinBox, QApplication, QComboBox, QHBoxLayout, QLabel, QLineEdit, QSlider,
                             QStackedWidget, QVBoxLayout, QWidget)

from .. import __version__, content, instances, migrate, net, osdep, paths, procs, shared, skins, updater, winscreen, xscreen
from ..prism import Prism
from .account import AccountScreen
from .common import STYLE, button, hbox, label, message, run_job
from .create import Busy, CustomPackScreen, McosPacksScreen, ModrinthPacksScreen, NewPackScreen, Screen
from .grid import move_focus
from .home import HomeScreen
from .pack import AddContentScreen, PackScreen, open_folder
from .play import CrashScreen, PlayScreen
from .signin import SignInScreen
from .stream import StreamView

ISSUES = "https://github.com/MCOperatingSystem/MC-launcher/issues/new"


def open_shared(folder):
    os.makedirs(folder, exist_ok=True)
    open_folder(folder)


class SettingsScreen(Screen):
    def __init__(self, window):
        super().__init__("Settings")
        self.window = window
        self.outer.addWidget(label(f"MC OS Launcher {__version__}", "subtitle"))
        self.prism_line = label("", "dim")
        self.outer.addWidget(self.prism_line)
        self.outer.addWidget(hbox(
            button("Open the launcher's folder", lambda: open_folder(paths.root())),
            button("Show Prism Launcher", self.show_prism),
            button("Report a problem", lambda: open_folder(ISSUES)), None))
        self.outer.addWidget(label("Prism Launcher starts the game for the MC OS Launcher. You never need it, "
                                   "but “Show Prism Launcher” opens its own window" + (" inside this one" if osdep.LINUX else "")
                                   + " for anything "
                                   "it can do that this launcher can't.", "dim"))
        self.stream_area = QWidget()
        sl = QVBoxLayout(self.stream_area)
        sl.setContentsMargins(0, 0, 0, 0)
        self.stream = StreamView(xscreen.shared())
        sl.addWidget(self.stream, 1)
        sl.addWidget(hbox(None, button("Close Prism Launcher", self.close_prism)))
        self.stream_area.hide()
        self.outer.addWidget(self.stream_area, 1)
        self.outer.addStretch()
        self.proc = None

    def refresh(self):
        prism = Prism.find()
        self.prism_line.setText(f"Prism Launcher: {' '.join(prism.command)}" if prism
                                else "Prism Launcher isn't installed.")

    def show_prism(self):
        prism = Prism.find()
        if prism and not osdep.LINUX:
            prism.prepare()
            prism.stop_hidden()
            prism.start_hidden([], winscreen.PrismWindows())
            return
        if not prism or not xscreen.VirtualScreen.available():
            return
        xscreen.shared().start()
        prism.prepare()
        prism.stop_hidden()
        self.proc = prism.start_hidden([], xscreen.shared())
        self.stream_area.show()
        self.stream.start()
        self.stream.setFocus()

    def close_prism(self):
        from .. import procs
        self.stream.stop()
        self.stream_area.hide()
        if self.proc:
            procs.stop_tree(self.proc.pid)
            self.proc = None
            self.window.after_prism_changes()

    def hideEvent(self, e):
        if self.proc:
            self.close_prism()
        super().hideEvent(e)


class KeyNav(QObject):
    """Arrow keys move between buttons and tiles; Esc goes back."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window

    def eventFilter(self, obj, e):
        if e.type() != QEvent.Type.KeyPress or not self.window.isActiveWindow():
            return False
        focus = QApplication.focusWidget()
        key = e.key()
        if isinstance(focus, StreamView) or type(focus).__name__ in ("QWebEngineView", "RenderWidgetHostViewQtDelegateWidget"):
            return False
        if focus is not None and focus.window() is not self.window:
            return False
        if key == Qt.Key.Key_Escape:
            if isinstance(focus, QComboBox) and focus.view().isVisible():
                return False
            return self.window.back_key()
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right):
            if isinstance(focus, (QLineEdit, QAbstractSpinBox)) and key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                return False
            if isinstance(focus, QSlider) and key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                return False
            if isinstance(focus, QComboBox) and focus.view().isVisible():
                return False
            if isinstance(focus, QComboBox) and key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and e.modifiers():
                return False
            return move_focus(self.window, key)
        return False


def head_picture(png, size):
    """The player's Minecraft head from their skin: the face with the hat layer on top."""
    from PyQt6.QtGui import QImage, QPainter
    img = QImage.fromData(png)
    if img.isNull() or img.width() < 64:
        return None
    scale = img.width() // 64
    face = img.copy(8 * scale, 8 * scale, 8 * scale, 8 * scale)
    hat = img.copy(40 * scale, 8 * scale, 8 * scale, 8 * scale)
    out = QImage(8 * scale, 8 * scale, QImage.Format.Format_ARGB32)
    out.fill(0)
    p = QPainter(out)
    p.drawImage(0, 0, face)
    p.drawImage(0, 0, hat)
    p.end()
    return QPixmap.fromImage(out.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.FastTransformation))


class NoAccountScreen(Screen):
    """Play pressed with no Microsoft account: sign in, or play Minecraft's demo."""

    def __init__(self, window):
        super().__init__("Sign in to play", "The full game needs the Microsoft account you bought Minecraft "
                                            "with. Without one you can play the demo.")
        self.window = window
        self.pack = None
        self.sign_in = button("Sign in with Microsoft", self._sign_in, "primary")
        self.demo = button("Play the demo", self._demo)
        self.outer.addWidget(hbox(self.sign_in, self.demo, None))
        self.outer.addStretch()

    def show_for(self, pack):
        self.pack = pack
        self.sign_in.setFocus()

    def _sign_in(self):
        pack = self.pack
        self.window.start_signin(lambda: self.window.play(pack))

    def _demo(self):
        self.window.play(self.pack, demo=True)


class Window(QWidget):
    def __init__(self, fullscreen=True):
        super().__init__()
        self.setWindowTitle("MC OS Launcher")
        self.setWindowIcon(QIcon(paths.data("mcos-launcher.png")))
        self.setStyleSheet(STYLE)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # top bar
        bar = QWidget()
        bar.setStyleSheet("background: #0d0f12;")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(24, 10, 24, 10)
        bl.setSpacing(12)
        self.back_button = button("←  Back", self.back, "flat")
        bl.addWidget(self.back_button)
        logo = QLabel()
        logo.setPixmap(QPixmap(paths.data("mcos-launcher.png")).scaledToHeight(
            56, Qt.TransformationMode.FastTransformation))
        logo.setToolTip("MC OS Launcher")
        bl.addWidget(logo)
        bl.addStretch()
        # every pack's screenshots and Flashback replays, one press away
        bl.addWidget(button("Screenshots", lambda: open_shared(shared.screenshots_dir()), "flat"))
        bl.addWidget(button("Replays", lambda: open_shared(shared.flashback_dir()), "flat"))
        self.account_button = button("Sign in", self.open_account, "flat")
        bl.addWidget(self.account_button)
        bl.addWidget(button("Settings", self.open_settings, "flat"))
        # only on the home screen: elsewhere players took it for "close this screen"
        self.close_button = button("✕  Quit", self.close, "flat")
        bl.addWidget(self.close_button)
        lay.addWidget(bar)
        self.problem = label("", "error")
        self.problem.setStyleSheet("background: #3a1f1f; color: #ffb4ae; padding: 10px 24px;")
        self.problem.hide()
        lay.addWidget(self.problem)
        self.problem_timer = QTimer(self)
        self.problem_timer.setSingleShot(True)
        self.problem_timer.timeout.connect(self.problem.hide)

        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        self.home = HomeScreen()
        self.new = NewPackScreen()
        self.mcos = McosPacksScreen()
        self.modrinth = ModrinthPacksScreen()
        self.custom = CustomPackScreen()
        self.pack = PackScreen()
        self.add = AddContentScreen()
        self.busy = Busy()
        self.play_screen = PlayScreen()
        self.crash = CrashScreen()
        self.signin = SignInScreen()
        self.account = AccountScreen()
        self.settings = SettingsScreen(self)
        self.no_account = NoAccountScreen(self)
        for w in (self.home, self.new, self.mcos, self.modrinth, self.custom, self.pack, self.add, self.busy,
                  self.play_screen, self.crash, self.signin, self.account, self.settings, self.no_account):
            self.stack.addWidget(w)
        self.history = []
        self.after_signin = None
        self.current_pack = None

        self.home.open_pack.connect(self.open_pack)
        self.home.play_pack.connect(self.play)
        self.home.new_pack.connect(lambda kind: self.choose_new(kind) if kind else self.go(self.new))
        self.new.chosen.connect(self.choose_new)
        self.mcos.install.connect(self.install_mcos)
        self.modrinth.install.connect(self.install_modrinth)
        self.modrinth.import_file.connect(
            lambda path: self._install(f"Importing {os.path.basename(path)}",
                                       lambda status: content.install_mrpack_file(path, status)))
        self.custom.create.connect(self.install_custom)
        self.pack.play.connect(self.play)
        self.pack.add_content.connect(self.open_add)
        self.pack.deleted.connect(self.go_home)
        self.home.delete_pack.connect(self.ask_delete)
        self.add.changed.connect(lambda: None)
        self.play_screen.done.connect(self.after_play)
        self.play_screen.started.connect(self.game_started)
        self.crash.play_again.connect(lambda: self.play(self.current_pack))
        self.crash.back.connect(lambda: self.open_pack(self.current_pack, replace=True))
        self.signin.finished.connect(self.signed_in)
        self.account.sign_in.connect(lambda: self.start_signin(None))

        self.nav = KeyNav(self)
        QApplication.instance().installEventFilter(self.nav)
        QShortcut(QKeySequence("F11"), self, self.toggle_fullscreen)
        self.fullscreen = fullscreen
        self.go(self.home, remember=False)
        self.update_account()
        if fullscreen:
            # the whole screen even where no window manager handles "fullscreen" (gamescope does)
            self.setGeometry(QApplication.primaryScreen().geometry())
            self.showFullScreen()
        else:
            self.resize(1400, 900)
            self.show()

    # ---- moving between screens ----

    def go(self, screen, remember=True):
        current = self.stack.currentWidget()
        if remember and current is not None and current is not screen and current not in (self.busy,):
            self.history.append(current)
        self.stack.setCurrentWidget(screen)
        self.back_button.setVisible(screen is not self.home and screen not in (self.busy, self.play_screen))
        self.close_button.setVisible(screen is self.home)
        if screen is self.home:
            self.history.clear()
            self.home.refresh()
        elif screen is self.settings:
            self.settings.refresh()

    def ask_delete(self, pack):
        self.open_pack(pack)
        self.pack.press_delete()

    def show_problem(self, text):
        self.problem.setText(text)
        self.problem.show()
        self.problem_timer.start(10000)

    def go_home(self):
        self.go(self.home, remember=False)

    def back(self, leaving_play=False):
        current = self.stack.currentWidget()
        if current is self.busy or (current is self.play_screen and not leaving_play):
            return
        if current is self.signin:
            self.signin.stop(False)
            return
        while self.history:
            screen = self.history.pop()
            if screen not in (self.busy, self.play_screen, self.crash, self.signin):
                if screen is self.pack and self.current_pack:
                    self.pack.show_pack(self.current_pack)
                self.go(screen, remember=False)
                if screen is self.home:
                    self.home.refresh()
                return
        self.go_home()

    def back_key(self):
        current = self.stack.currentWidget()
        if current is self.home or current in (self.busy, self.play_screen):
            return False
        self.back()
        return True

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    # ---- packs ----

    def open_pack(self, pack, replace=False):
        self.current_pack = pack
        self.pack.show_pack(pack)
        self.go(self.pack, remember=not replace)

    def open_add(self, pack, kind):
        self.add.open(pack, kind)
        self.go(self.add)

    def choose_new(self, kind):
        if kind == "mcos":
            self.mcos.refresh()
            self.go(self.mcos)
        elif kind == "modrinth":
            self.go(self.modrinth)
            self.modrinth.refresh()
        else:
            self.go(self.custom)

    def _install(self, title, fn):
        self.busy.show_work(title, "Starting…")
        self.go(self.busy)

        def failed(e):
            self.back()
            screen = self.stack.currentWidget()
            err = label(message(e), "error")
            if hasattr(screen, "outer"):
                screen.outer.insertWidget(2, err)
                QTimer.singleShot(12000, err.deleteLater)

        def done(pack):
            try:
                self.open_pack(pack, replace=True)
            except Exception:
                self.go_home()  # the pack is made: never leave the player on the progress bar
                raise

        run_job(fn, done, failed, self.busy.set_status)

    def install_mcos(self, entry, defaults, minecraft):
        self._install(f"Making {entry.get('name')}",
                      lambda status: content.install_mcos_pack(entry, defaults, minecraft, status))

    def install_modrinth(self, hit, minecraft):
        def work(status):
            from .. import modrinth
            status("Finding the right version…")
            project = modrinth.project(hit["id"])
            vs = modrinth.versions(hit["id"], None, minecraft)
            vs = [v for v in vs if v.get("version_type") == "release"] or vs
            if not vs:
                raise content.InstallError(f"{hit['title']} has no version for Minecraft {minecraft}.")
            return content.install_mrpack(vs[0], project, status)
        self._install(f"Getting {hit['title']}", work)

    def install_custom(self, name, mc, loader, loader_version):
        self._install(f"Making {name}",
                      lambda status: content.install_custom(name, mc, loader, loader_version, status))

    # ---- playing ----

    def play(self, pack, demo=False):
        if pack is None:
            return
        self.current_pack = pack
        prism = Prism.find()
        if prism and not demo and not prism.playable_account():
            self.no_account.show_for(pack)
            self.go(self.no_account)
            return
        self.go(self.play_screen)
        self.play_screen.play(pack, demo=demo)

    def game_started(self, pack):
        """The game's window is open: back to where the player pressed Play (it can start more)."""
        if self.stack.currentWidget() is self.play_screen:
            self.back(leaving_play=True)

    def after_play(self, result):
        pack = result.get("pack") or self.current_pack
        kind = result.get("result")
        if kind == "ok":
            # a game closed normally: the launcher stays where the player is, with fresh numbers
            current = self.stack.currentWidget()
            if current is self.home:
                self.home.refresh()
            elif current is self.pack and self.current_pack and self.current_pack.folder == pack.folder:
                self.pack.show_pack(pack)
            elif current is self.play_screen and result.get("starting"):
                self.back(leaving_play=True)
            return
        if kind == "cancelled":
            if self.stack.currentWidget() is self.play_screen and result.get("starting"):
                self.back(leaving_play=True)
            return
        self.current_pack = pack
        self.show_again()
        if kind == "signin":
            self.no_account.show_for(pack)
            self.go(self.no_account)
        elif kind in ("crashed", "failed", "stuck"):
            self.crash.show_result(pack, result)
            self.go(self.crash, remember=False)
        elif kind == "error":
            self.open_pack(pack, replace=True)
            self.pack.detail.setText(result.get("detail", ""))
        else:
            self.go_home()

    def show_again(self):
        if self.fullscreen:
            self.setGeometry(QApplication.primaryScreen().geometry())
            self.showFullScreen()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    # ---- account ----

    def start_signin(self, then):
        self.after_signin = then
        self.go(self.signin)
        self.signin.start()

    def signed_in(self, ok):
        then, self.after_signin = self.after_signin, None
        self.after_prism_changes()
        if ok and then:
            then()
        elif ok:
            self.open_account()
        else:
            self.leave_signin()

    def leave_signin(self):
        """Back to where the player was before signing in (back() on the sign-in screen cancels it,
        which comes here)."""
        while self.history:
            screen = self.history.pop()
            if screen not in (self.busy, self.play_screen, self.crash, self.signin):
                if screen is self.pack and self.current_pack:
                    self.pack.show_pack(self.current_pack)
                self.go(screen, remember=False)
                return
        self.go_home()

    def after_prism_changes(self):
        self.update_account()

    def update_account(self):
        prism = Prism.find()
        account = prism.playable_account() if prism else None
        self.account_button.setText(f"  {account['name']}" if account else "Sign in")
        self.account_button.setIcon(QIcon())
        if not account:
            return
        skin = account.get("skin") or {}
        name = account["name"]

        def work(status):
            if skin.get("data"):
                return base64.b64decode(skin["data"])
            if skin.get("url"):
                return skins.texture(skin["url"])
            return None

        def done(png):
            head = head_picture(png, 32) if png else None
            if head is not None and self.account_button.text().strip() == name:
                self.account_button.setIcon(QIcon(head))
                self.account_button.setIconSize(head.size())

        run_job(work, done, lambda e: None)

    def open_account(self):
        prism = Prism.find()
        if prism and not prism.playable_account():
            self.start_signin(None)
            return
        self.account.refresh()
        self.go(self.account)

    def open_settings(self):
        self.go(self.settings)

    def closeEvent(self, e):
        """Closing the launcher ends it for sure: its helpers are stopped, then it kills itself (a
        background job must never keep it running). A Minecraft that's still open keeps running."""
        try:
            if self.stack.currentWidget() is self.signin:
                self.signin.stop(False)
            shut_down_helpers()
        except Exception:
            pass
        super().closeEvent(e)
        os.kill(os.getpid(), osdep.KILL)


def shut_down_helpers():
    """The launcher's own processes: the sign-in page, hidden Prisms and their virtual screen. Left
    alone while a game runs (its Prism is on that screen)."""
    for pid in procs.descendants(os.getpid()):
        if not procs.is_game(pid):
            procs.stop_tree(pid, wait=1.0)
    playing = any(procs.is_game(p) and "org.prismlauncher.EntryPoint" in " ".join(procs.cmdline(p))
                  for p in procs.all_pids() if not procs.zombie(p))
    if playing:
        return
    prism = Prism.find()
    if prism:
        prism.stop_hidden(keep_games=True)
    xscreen.shared().stop()


def startup():
    """Before the window: old packs, the updater's scripts, tested updates, half-made packs.
    Returns the names of the half-made packs that were put away."""
    os.makedirs(paths.root(), exist_ok=True)
    migrate.run()
    try:
        updater.write_scripts()
    except OSError:
        pass
    net.write_json(os.path.join(paths.root(), "launcher.pid"), {"pid": os.getpid()})
    try:
        updater.Updater(lambda line: None).apply_pending(launcher_starting=True)
    except Exception:
        pass
    instances.empty_trash()
    return instances.tidy_unfinished()


def log_file():
    folder = os.path.join(paths.root(), "logs")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "launcher.log")


def keep_running(kind, value, tb):
    """A mistake in the launcher must never close it (PyQt would end the program): write it down,
    say so in plain words, carry on."""
    text = "".join(traceback.format_exception(kind, value, tb))
    sys.stderr.write(text)
    try:
        with open(log_file(), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass
    app = QApplication.instance()
    window = getattr(app, "window", None)
    if window is not None:
        try:
            window.show_problem("Something went wrong there, but you can keep going. "
                                "If it keeps happening, report it from Settings.")
        except Exception:
            pass


def main(argv):
    windowed = "--window" in argv
    sys.excepthook = keep_running
    try:  # a log from the last run, small
        if os.path.getsize(log_file()) > 2_000_000:
            os.replace(log_file(), log_file() + ".old")
    except OSError:
        pass
    app = QApplication([argv[0]] + [a for a in argv[1:] if a.startswith("-platform")])
    app.setApplicationName("MC OS Launcher")
    app.setDesktopFileName("mcos-launcher")
    # windows come and go (sign-in page, Prism): only the Quit button ends the launcher
    app.setQuitOnLastWindowClosed(False)
    font = app.font()
    font.setPixelSize(17)
    app.setFont(font)
    unfinished = startup()
    app.window = Window(fullscreen=not windowed)  # kept alive while the app runs
    if unfinished:
        app.window.show_problem(f"{', '.join(unfinished)} didn't finish downloading, so it isn't in your packs. "
                                "Press New pack to make it again.")
    code = app.exec()
    try:
        os.unlink(os.path.join(paths.root(), "launcher.pid"))
    except OSError:
        pass
    return code
