import io
import json
import os
import zipfile

import helpers  # noqa: F401
from mcos_launcher import content, instances


def mod_bytes(mod_id, version):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"id": mod_id, "version": version}))
    return buf.getvalue()


def mrpack(minecraft, loader, overrides):
    key = {"fabric": "fabric-loader", "quilt": "quilt-loader"}.get(loader, loader)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("modrinth.index.json", json.dumps({"name": "Other", "files": [],
                                                      "dependencies": {"minecraft": minecraft,
                                                                       key: "0.17.0"}}))
        for name, data in overrides.items():
            z.writestr("overrides/" + name, data)
    return buf.getvalue()


class MergeTest(helpers.TempHome):
    def setUp(self):
        super().setUp()
        self.pack = instances.create("Mine", "26.2", "fabric")
        mods = self.pack.content_folder("mods")
        for name, (mod_id, v) in {"sodium-0.9.2.jar": ("sodium", "0.9.2"), "lithium-0.15.jar": ("lithium", "0.15")}.items():
            with open(os.path.join(mods, name), "wb") as f:
                f.write(mod_bytes(mod_id, v))
        os.makedirs(os.path.join(self.pack.folder, "config"))
        with open(os.path.join(self.pack.folder, "config", "sodium.json"), "w") as f:
            f.write("mine")

    def test_merge_keeps_newer_mods_and_my_settings(self):
        raw = mrpack("26.2", "fabric", {"mods/sodium-0.9.4.jar": mod_bytes("sodium", "0.9.4"),
                                        "mods/lithium-0.14.jar": mod_bytes("lithium", "0.14"),
                                        "mods/fresh.jar": mod_bytes("fresh", "1.0"),
                                        "config/sodium.json": "theirs", "config/fresh.json": "new"})
        counts = content.merge_mrpack(self.pack, raw)
        self.assertEqual(counts, {"added": 1, "newer": 1, "kept": 1})
        files = sorted(m["file"] for m in self.pack.content("mods"))
        self.assertEqual(files, ["fresh.jar", "lithium-0.15.jar", "sodium-0.9.4.jar"])
        with open(os.path.join(self.pack.folder, "config", "sodium.json")) as f:
            self.assertEqual(f.read(), "mine")
        self.assertTrue(os.path.isfile(os.path.join(self.pack.folder, "config", "fresh.json")))
        self.assertFalse(os.path.exists(os.path.join(self.pack.folder, ".mcos-merge")))

    def test_other_version_is_refused(self):
        with self.assertRaises(content.InstallError):
            content.merge_mrpack(self.pack, mrpack("1.21.11", "fabric", {}))
        with self.assertRaises(content.InstallError):
            content.merge_mrpack(self.pack, mrpack("26.2", "neoforge", {}))
