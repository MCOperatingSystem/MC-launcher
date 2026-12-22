import json
import os
import zipfile

import helpers  # noqa: F401
from mcos_launcher import instances, modhunt


def jar(folder, mod_id, depends=None):
    path = os.path.join(folder, f"{mod_id}.jar")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"id": mod_id, "version": "1.0", "depends": depends or {}}))


class HuntTest(helpers.TempHome):
    def make(self, n, extra=()):
        pack = instances.create("P", "26.2", "fabric")
        mods = pack.content_folder("mods")
        for i in range(n):
            jar(mods, f"mod{i:02d}")
        for mod_id, deps in extra:
            jar(mods, mod_id, deps)
        return pack

    def test_finds_the_broken_mod(self):
        pack = self.make(20)
        tested = []

        def test(on):
            tested.append(on)
            return "crashed" if "mod13.jar" in on else "works"
        result = modhunt.hunt(pack, test)
        self.assertEqual(result["culprit"], ["mod13"])
        self.assertTrue(result["confirmed"])
        self.assertLessEqual(len(tested), 9)
        off = [m["file"] for m in pack.content("mods") if m["disabled"]]
        self.assertEqual(off, ["mod13.jar"])

    def test_mods_are_tested_with_what_they_need_and_dependents_go_off_too(self):
        pack = self.make(6, [("sodium", {}), ("iris", {"sodium": "*"})])

        def test(on):
            if "iris.jar" in on:
                assert "sodium.jar" in on, "Iris was tested without Sodium"
            return "crashed" if "sodium.jar" in on else "works"
        result = modhunt.hunt(pack, test)
        self.assertEqual(result["culprit"], ["sodium"])
        self.assertEqual(result["off"], ["iris"])
        off = sorted(m["file"] for m in pack.content("mods") if m["disabled"])
        self.assertEqual(off, ["iris.jar", "sodium.jar"])

    def test_vanilla_crash_is_not_a_mod(self):
        pack = self.make(3)
        result = modhunt.hunt(pack, lambda on: "crashed")
        self.assertIn("every mod off", result["result"])
        self.assertFalse(any(m["disabled"] for m in pack.content("mods")))
