import json
import os
import zipfile

import helpers  # noqa: F401
from mcos_launcher import crash, instances


def jar(folder, mod_id, version, depends=None, breaks=None):
    path = os.path.join(folder, f"{mod_id}-{version}.jar")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"id": mod_id, "name": mod_id.title(), "version": version,
                                                  "depends": depends or {}, "breaks": breaks or {}}))
    return path


class ConflictTest(helpers.TempHome):
    def test_version_ranges(self):
        self.assertTrue(crash.in_range("1.11.4+mc26.2", ["<=1.11.4"]))
        self.assertFalse(crash.in_range("1.11.5+mc26.2", ["<=1.11.4"]))
        self.assertTrue(crash.in_range("0.9.2+mc26.2", ["0.9.x"]))
        self.assertFalse(crash.in_range("0.10.0", ["0.9.x"]))
        self.assertTrue(crash.in_range("0.9.4-beta.1", ["<0.9.4"]))
        self.assertTrue(crash.in_range("26.2.1", ["~26.2"]))
        self.assertTrue(crash.in_range("1.0", [">=0.5 <2"]))

    def test_sodium_and_iris(self):
        pack = instances.create("A", "26.2", "fabric")
        mods = pack.content_folder("mods")
        sodium = crash.read_jar(jar(mods, "sodium", "0.9.4+mc26.2", breaks={"iris": "<=1.11.4"}))
        iris = crash.read_jar(jar(mods, "iris", "1.11.4+mc26.2", depends={"sodium": "0.9.x"}))
        self.assertTrue(crash.conflict(sodium, iris))
        old = crash.read_jar(jar(self.tmp, "sodium", "0.9.2+mc26.2", breaks={"iris": "<=1.10"}))
        self.assertIsNone(crash.conflict(old, iris))

    def test_never_turn_off_what_others_need(self):
        pack = instances.create("A", "26.2", "fabric")
        mods = pack.content_folder("mods")
        jar(mods, "sodium", "0.9.4")
        jar(mods, "iris", "1.11.4", depends={"sodium": "*"})
        jar(mods, "irisaddon", "1.0", depends={"iris": "*"})
        self.assertEqual(sorted(i for i, _ in crash.needs_it(pack, "sodium")), ["iris", "irisaddon"])
        self.assertEqual(crash.needs_it(pack, "irisaddon"), [])
