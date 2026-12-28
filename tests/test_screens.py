import os
import unittest
from unittest import mock

from helpers import TempHome

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PyQt6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Screens(TempHome):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication(["test"])
        from mcos_launcher import instances
        from mcos_launcher.ui.app import Window
        self.window = Window(fullscreen=False)
        self.pack = instances.create("Survival", "26.2", "fabric", "0.17.0", kind="mcos")
        with open(os.path.join(self.pack.folder, "mods", "sodium-1.0.jar"), "wb"):
            pass

    def tearDown(self):
        self.window.deleteLater()
        self.app.processEvents()
        super().tearDown()

    def install(self):
        """Makes a pack like the New pack screens do, with the work already finished."""
        from mcos_launcher.ui import app
        with mock.patch.object(app, "run_job", lambda fn, done, failed, status: done(fn(status))):
            self.window._install("Making Survival", lambda status: self.pack)

    def test_a_pack_opens(self):
        self.window.open_pack(self.pack)
        self.assertIs(self.window.stack.currentWidget(), self.window.pack)
        self.assertEqual(self.window.pack.name.text(), "Survival")

    def test_a_new_pack_opens_when_it_is_made(self):
        self.install()
        self.assertIs(self.window.stack.currentWidget(), self.window.pack)

    def test_never_stuck_on_the_progress_bar(self):
        with mock.patch.object(self.window.pack, "show_pack", side_effect=RuntimeError("broken page")):
            with self.assertRaises(RuntimeError):
                self.install()
        self.assertIs(self.window.stack.currentWidget(), self.window.home)


if __name__ == "__main__":
    unittest.main()
