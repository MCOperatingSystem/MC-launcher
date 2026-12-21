import os
import unittest

import helpers  # noqa: F401
from mcos_launcher import ini


class IniTest(helpers.TempHome):
    def test_update_keeps_other_keys_and_sections(self):
        path = os.path.join(self.tmp, "instance.cfg")
        with open(path, "w") as f:
            f.write("[General]\nname=Old\nkeep=1\n\n[Other]\nx=2\n")
        ini.update(path, "General", {"name": "New", "added": "yes", "keep": None})
        lines = ini.read_lines(path)
        self.assertEqual(ini.get(lines, "General", "name"), "New")
        self.assertEqual(ini.get(lines, "General", "added"), "yes")
        self.assertIsNone(ini.get(lines, "General", "keep"))
        self.assertEqual(ini.get(lines, "Other", "x"), "2")
        text = open(path).read()
        self.assertLess(text.index("added=yes"), text.index("[Other]"))

    def test_new_file_and_section(self):
        path = os.path.join(self.tmp, "new.cfg")
        ini.update(path, "General", {"a": "1"})
        self.assertEqual(ini.get(ini.read_lines(path), "General", "a"), "1")


if __name__ == "__main__":
    unittest.main()
