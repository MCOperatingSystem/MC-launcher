import os
import unittest

import helpers  # noqa: F401
from mcos_launcher import instances, shared


class SharedTest(helpers.TempHome):
    def test_folders_become_one(self):
        a = instances.create("A", "1.21.11")
        b = instances.create("B", "1.21.11")
        os.makedirs(os.path.join(a.folder, "screenshots"))
        with open(os.path.join(a.folder, "screenshots", "shot.png"), "w") as f:
            f.write("a")
        target = os.path.join(self.tmp, "pics")
        for p in (a, b):
            shared.link_folder(p.folder, "screenshots", target)
        self.assertTrue(os.path.islink(os.path.join(a.folder, "screenshots")))
        self.assertTrue(os.path.isfile(os.path.join(b.folder, "screenshots", "shot.png")))
        shared.link_folder(a.folder, "screenshots", target)  # again: nothing changes
        self.assertEqual(os.listdir(target), ["shot.png"])

    def test_keybinds_follow_the_player(self):
        a = instances.create("A", "1.21.11")
        b = instances.create("B", "26.2")
        with open(os.path.join(a.folder, "options.txt"), "w") as f:
            f.write("fov:0.5\nkey_key.jump:key.keyboard.j\n")
        os.makedirs(os.path.join(a.folder, "config"))
        with open(os.path.join(a.folder, "config", "keybindprofiles.json"), "w") as f:
            f.write("{}")
        shared.keybinds_out(a)
        with open(os.path.join(b.folder, "options.txt"), "w") as f:
            f.write("fov:0.9\nkey_key.jump:key.keyboard.space\n")
        shared.keybinds_in(b)
        text = open(os.path.join(b.folder, "options.txt")).read()
        self.assertIn("key_key.jump:key.keyboard.j", text)
        self.assertIn("fov:0.9", text)
        self.assertTrue(os.path.isfile(os.path.join(b.folder, "config", "keybindprofiles.json")))


if __name__ == "__main__":
    unittest.main()
