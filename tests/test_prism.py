import json
import os
import unittest

import helpers  # noqa: F401
from mcos_launcher import ini
from mcos_launcher.prism import Prism


class PrismInstanceTest(helpers.TempHome):
    def setUp(self):
        super().setUp()
        self.prism = Prism(["prismlauncher"], os.path.join(self.tmp, "prism"))
        os.makedirs(self.prism.data_dir)
        with open(self.prism.cfg, "w") as f:
            f.write("[General]\nPostExitCommand=/usr/libexec/mcos-minecraft-keybinds push\n")
        self.game = os.path.join(self.tmp, "game")
        os.makedirs(self.game)

    def test_fabric_instance(self):
        spec = {"name": "Test", "minecraft": "1.21.11", "loader": "fabric", "loader_version": "0.17.3",
                "game_dir": self.game, "memory": 4096, "account": "abc", "wrapper": "/x/game-env"}
        iid = self.prism.write_instance(spec)
        folder = os.path.join(self.prism.instances_dir(), iid)
        pack = json.load(open(os.path.join(folder, "mmc-pack.json")))
        uids = [c["uid"] for c in pack["components"]]
        self.assertEqual(uids, ["net.minecraft", "net.fabricmc.intermediary", "net.fabricmc.fabric-loader"])
        self.assertEqual(os.path.realpath(os.path.join(folder, "minecraft")), os.path.realpath(self.game))
        cfg = ini.read_lines(os.path.join(folder, "instance.cfg"))
        self.assertEqual(ini.get(cfg, "General", "MaxMemAlloc"), "4096")
        self.assertEqual(ini.get(cfg, "General", "InstanceAccountId"), "abc")
        self.assertEqual(ini.get(cfg, "General", "WrapperCommand"), "/x/game-env")
        self.assertEqual(ini.get(cfg, "General", "PostExitCommand"), "/usr/libexec/mcos-minecraft-keybinds push")
        self.assertIn("noGui", ini.get(cfg, "General", "JvmArgs"))

        # writing again without the extras takes them back out
        spec.update(memory=None, wrapper=None)
        self.prism.write_instance(spec, iid)
        cfg = ini.read_lines(os.path.join(folder, "instance.cfg"))
        self.assertIsNone(ini.get(cfg, "General", "MaxMemAlloc"))
        self.assertIsNone(ini.get(cfg, "General", "WrapperCommand"))

    def test_forge_version_prefix(self):
        spec = {"name": "F", "minecraft": "1.20.1", "loader": "forge", "loader_version": "1.20.1-47.3.0",
                "game_dir": self.game}
        iid = self.prism.write_instance(spec)
        pack = json.load(open(os.path.join(self.prism.instances_dir(), iid, "mmc-pack.json")))
        self.assertEqual(pack["components"][-1], {"uid": "net.minecraftforge", "version": "47.3.0"})


if __name__ == "__main__":
    unittest.main()
