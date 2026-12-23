import os
import tempfile
import time
import unittest
from unittest import mock

import helpers  # noqa: F401
from mcos_launcher import prism


class ExitTest(unittest.TestCase):
    def launch(self, folder):
        l = prism.Launch.__new__(prism.Launch)
        l.game_dir, l.shared_folder, l.started, l.pid, l.iid = folder, False, time.time() - 5, 123, "x"
        l.process = mock.Mock(poll=lambda: None)
        l.prism = mock.Mock()
        return l

    def test_game_that_never_quits_after_its_window_closed_is_stopped(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            with open(os.path.join(d, "logs", "latest.log"), "w") as f:
                f.write("[12:00:00] [Render thread/INFO]: Sound engine started\n"
                        "[12:05:00] [Render thread/INFO]: Stopping!\n")
            l = self.launch(d)
            with mock.patch.object(prism.time, "sleep"), \
                    mock.patch.object(prism.Launch, "_game_alive", return_value=True), \
                    mock.patch.object(prism.procs, "stop_tree") as stop:
                clock = iter(range(0, 10000, 5))
                with mock.patch.object(prism.time, "time", side_effect=lambda: next(clock) + l.started + 10):
                    l.wait_for_exit(linger=20)
            stop.assert_called_once_with(123)

    def test_running_game_is_not_stopped(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            with open(os.path.join(d, "logs", "latest.log"), "w") as f:
                f.write("[12:00:00] [Render thread/INFO]: Sound engine started\n")
            l = self.launch(d)
            alive = iter([True] * 20 + [False] * 5)
            with mock.patch.object(prism.time, "sleep"), \
                    mock.patch.object(prism.Launch, "_game_alive", side_effect=lambda: next(alive)), \
                    mock.patch.object(prism.procs, "stop_tree") as stop:
                l.wait_for_exit(linger=20)
            stop.assert_not_called()
