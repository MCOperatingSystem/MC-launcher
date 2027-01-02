import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import helpers
from mcos_launcher import prism


class ExitTest(helpers.TempHome):
    def launch(self, folder):
        l = prism.Launch.__new__(prism.Launch)
        l.game_dir, l.shared_folder, l.started, l.pid, l.iid = folder, False, time.time() - 5, 123, "x"
        l.process = mock.Mock(poll=lambda: None)
        l.prism = mock.Mock()
        return l

    def test_game_that_never_quits_after_its_window_closed_counts_as_closed(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            with open(os.path.join(d, "logs", "latest.log"), "w") as f:
                f.write("[12:00:00] [Render thread/INFO]: Sound engine started\n"
                        "[12:05:00] [Render thread/INFO]: Stopping!\n")
            l = self.launch(d)
            with mock.patch.object(prism.time, "sleep"), \
                    mock.patch.object(prism.Launch, "_game_alive", return_value=True), \
                    mock.patch.object(prism.threading, "Thread") as thread, \
                    mock.patch.object(prism.procs, "stop_tree") as stop:
                clock = iter(range(0, 10000, 5))
                with mock.patch.object(prism.time, "time", side_effect=lambda: next(clock) + l.started + 10):
                    l.wait_for_exit(linger=20)
            stop.assert_not_called()  # not right away: it may still be saving
            self.assertIs(thread.call_args.kwargs["target"], prism.end_when_idle)

    def test_leftover_java_ends_only_after_it_stopped_writing(self):
        writes = iter([0, 10, 20, 30] + [30] * 100)
        clock = iter(range(0, 10000, 5))
        with mock.patch.object(prism.time, "sleep"), \
                mock.patch.object(prism.time, "time", side_effect=lambda: next(clock)), \
                mock.patch.object(prism.procs, "alive", return_value=True), \
                mock.patch.object(prism.procs, "write_bytes", side_effect=lambda pid: next(writes)), \
                mock.patch.object(prism.procs, "stop_tree") as stop:
            prism.end_when_idle(123, quiet=60)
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

    @unittest.skipUnless(sys.platform.startswith("linux"), "the wrapper is only for Linux")
    def test_wrapper_notes_how_the_game_ended(self):
        wrapper = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "libexec", "game-env")
        l = self.launch(self.tmp)
        l.prism.instances_dir.return_value = self.tmp
        l.ooms = prism.procs.out_of_memory_kills()
        os.makedirs(os.path.join(self.tmp, "x"))
        self.assertIsNone(l.ending()["code"])
        env = dict(os.environ, INST_DIR=os.path.join(self.tmp, "x"))
        for script, code in (("exit 0", 0), ("exit 255", 255), ("kill -9 $$", 137)):
            done = subprocess.run([wrapper, "sh", "-c", script], env=env, stderr=subprocess.DEVNULL)
            self.assertEqual((done.returncode, l.ending()["code"]), (code, code))

    def test_wrapper_is_not_taken_for_the_game(self):
        game = ["/usr/bin/java", "-cp", "x", "org.prismlauncher.EntryPoint"]
        for command, expected in ((game, True), (["/bin/sh", "/usr/lib/mcos-launcher/game-env"] + game, False)):
            with mock.patch.object(prism.procs, "cmdline", return_value=command):
                self.assertIs(prism.procs.is_game(1), expected)
