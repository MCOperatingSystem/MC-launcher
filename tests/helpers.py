import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))


class TempHome(unittest.TestCase):
    """Every test gets its own launcher folder and data folder."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self._env = dict(os.environ)
        os.environ["MCOS_LAUNCHER_HOME"] = os.path.join(self.tmp, "launcher")
        os.environ["XDG_DATA_HOME"] = os.path.join(self.tmp, "data")
        os.makedirs(os.environ["MCOS_LAUNCHER_HOME"])

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        self._tmp.cleanup()
