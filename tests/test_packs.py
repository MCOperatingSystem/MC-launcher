import json
import os
import unittest

import helpers  # noqa: F401
from mcos_launcher import instances, migrate


class PackTest(helpers.TempHome):
    def test_create_content_and_disable(self):
        pack = instances.create("My pack", "1.21.11", "fabric", "0.17.3")
        mods = os.path.join(pack.folder, "mods")
        os.makedirs(mods, exist_ok=True)
        open(os.path.join(mods, "sodium-fabric-0.6.jar"), "wb").close()
        pack.remember("mods", "sodium-fabric-0.6.jar", name="Sodium", source="modrinth", projectId="AANobbMI")
        [m] = pack.content("mods")
        self.assertEqual(m["name"], "Sodium")
        self.assertFalse(m["disabled"])
        pack.set_disabled("mods", "sodium-fabric-0.6.jar", True)
        self.assertTrue(os.path.exists(os.path.join(mods, "sodium-fabric-0.6.jar.disabled")))
        [m] = instances.load(pack.folder).content("mods")
        self.assertTrue(m["disabled"])
        self.assertEqual(m["name"], "Sodium")

    def test_unique_names(self):
        a = instances.create("Pack", "1.21.11")
        b = instances.create("Pack", "1.21.11")
        self.assertNotEqual(a.folder, b.folder)
        self.assertNotEqual(a.name, b.name)
        self.assertEqual(len(instances.all_packs()), 2)

    def test_delete_goes_to_trash(self):
        pack = instances.create("Gone", "1.21.11")
        instances.delete(pack)
        self.assertFalse(os.path.exists(pack.folder))
        self.assertEqual(instances.all_packs(), [])


class MigrateTest(helpers.TempHome):
    def test_old_launcher_pack(self):
        folder = os.path.join(os.environ["MCOS_LAUNCHER_HOME"], "instances", "OldPack")
        os.makedirs(os.path.join(folder, "disabledmods"))
        open(os.path.join(folder, "disabledmods", "off.jar"), "wb").close()
        old = {"id": "1.21.11", "launcher": {
            "name": "Old Pack", "vanillaInstance": True,
            "loaderVersion": {"type": "Fabric", "version": "0.17.3"},
            "mods": [{"file": "off.jar", "type": "mods", "name": "Off", "disabled": True,
                      "modrinthProject": {"id": "P1"}, "modrinthVersion": {"id": "V1", "version_number": "1"}}]}}
        with open(os.path.join(folder, "instance.json"), "w") as f:
            json.dump(old, f)
        pack = migrate.convert(folder)
        self.assertEqual(pack.name, "Old Pack")
        self.assertEqual(pack.loader, "fabric")
        self.assertTrue(pack.follows_minecraft)
        self.assertTrue(os.path.exists(os.path.join(folder, "mods", "off.jar.disabled")))
        [m] = pack.content("mods")
        self.assertTrue(m["disabled"])
        self.assertEqual(m.get("projectId"), "P1")


if __name__ == "__main__":
    unittest.main()
