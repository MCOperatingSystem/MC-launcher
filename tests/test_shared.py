import json
import os
import unittest

import helpers  # noqa: F401
from mcos_launcher import instances, osdep, shared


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
        self.assertTrue(osdep.is_link(os.path.join(a.folder, "screenshots")))
        self.assertTrue(os.path.isfile(os.path.join(b.folder, "screenshots", "shot.png")))
        shared.link_folder(a.folder, "screenshots", target)  # again: nothing changes
        self.assertEqual(os.listdir(target), ["shot.png"])

    def test_keybinds_follow_the_player(self):
        a = instances.create("A", "1.21.11")
        b = instances.create("B", "26.2")
        with open(os.path.join(a.folder, "options.txt"), "w") as f:
            f.write("version:4700\nfov:0.5\nresourcePacks:[\"vanilla\",\"file/A.zip\"]\nkey_key.jump:key.keyboard.j\n")
        os.makedirs(os.path.join(a.folder, "config"))
        with open(os.path.join(a.folder, "config", "keybindprofiles.json"), "w") as f:
            f.write("{}")
        self._add_mod(a)
        shared.keybinds_out(a)
        with open(os.path.join(b.folder, "options.txt"), "w") as f:
            f.write("version:4800\nfov:0.9\nkey_key.jump:key.keyboard.space\n")
        shared.keybinds_in(b)
        text = open(os.path.join(b.folder, "options.txt")).read()
        self.assertIn("key_key.jump:key.keyboard.j", text)
        self.assertIn("fov:0.5", text)  # every option is shared
        self.assertNotIn("file/A.zip", text)  # but not which resource packs are on
        self.assertIn("version:4800", text)  # nor the file's format version
        self.assertNotIn("version:4700", text)
        self.assertTrue(os.path.isfile(os.path.join(b.folder, "config", "keybindprofiles.json")))

    def _add_mod(self, pack):
        os.makedirs(pack.content_folder("mods"), exist_ok=True)
        with open(os.path.join(pack.content_folder("mods"), "keybind-profiles-1.2.1+26.4-fabric.jar"), "w"):
            pass

    def _start(self, pack):
        shared.keybinds_in(pack)
        shared.playing(pack)

    def _play(self, pack, key):
        """The player binds jump to `key` in the game."""
        os.makedirs(os.path.join(pack.folder, "config"), exist_ok=True)
        with open(os.path.join(pack.folder, "options.txt"), "w") as f:
            f.write(f"version:4700\nkey_key.jump:{key}\n")
        with open(os.path.join(pack.folder, "config", "keybindprofiles.json"), "w") as f:
            f.write(key)

    def _keys(self, pack):
        with open(os.path.join(pack.folder, "options.txt")) as f:
            options = f.read()
        with open(os.path.join(pack.folder, "config", "keybindprofiles.json")) as f:
            return options.split("key_key.jump:")[1].split("\n")[0], f.read()

    def test_unbound_key_stays_when_the_launcher_was_closed_first(self):
        a = instances.create("A", "26.4")
        b = instances.create("B", "26.4")
        self._add_mod(a)
        self._add_mod(b)
        self._start(a)
        self._play(a, "key.keyboard.space")
        shared.keybinds_out(a)
        self._start(a)
        self._play(a, "key.keyboard.unknown")  # and the launcher never sees the game end
        self._start(a)
        self.assertEqual(self._keys(a), ("key.keyboard.unknown",) * 2)
        self._start(b)
        self.assertEqual(self._keys(b), ("key.keyboard.unknown",) * 2)

    def test_an_older_game_never_undoes_a_newer_change(self):
        a = instances.create("A", "26.4")
        b = instances.create("B", "26.4")
        self._add_mod(a)
        self._add_mod(b)
        self._start(a)
        self._play(a, "key.keyboard.j")
        self._start(b)  # takes A's key
        self._start(a)  # cancelled before the game opened
        self._play(b, "key.keyboard.unknown")
        shared.keybinds_out(b)
        self._start(b)
        self.assertEqual(self._keys(b), ("key.keyboard.unknown",) * 2)
        self._start(a)
        self.assertEqual(self._keys(a), ("key.keyboard.unknown",) * 2)

    def test_key_unbound_in_a_pack_without_the_mod_stays_unbound(self):
        plain = instances.create("Plain", "26.4.1")
        modded = instances.create("Modded", "26.4", "fabric")
        self._add_mod(modded)
        profile = os.path.join(modded.folder, "config", "keybindprofiles.json")

        def write(pack, jump):
            with open(os.path.join(pack.folder, "options.txt"), "w") as f:
                f.write(f"version:4700\nkey_key.jump:{jump}\nkey_key.back:key.keyboard.s\n")

        self._start(modded)
        os.makedirs(os.path.dirname(profile), exist_ok=True)
        write(modded, "key.keyboard.space")
        with open(profile, "w") as f:  # "Other" isn't in use; key.new is a key only another version has
            json.dump({"active": "Mine", "profiles": [
                {"name": "Other", "keys": {"key.jump": "key.keyboard.o"}},
                {"name": "Mine", "keys": {"key.jump": "key.keyboard.space", "key.back": "key.keyboard.f24"}}]}, f)
        shared.keybinds_out(modded)
        self._start(plain)
        write(plain, "key.keyboard.unknown")
        shared.keybinds_out(plain)
        self._start(modded)
        with open(profile) as f:
            other, mine = json.load(f)["profiles"]
        self.assertEqual(mine["keys"], {"key.jump": "key.keyboard.unknown", "key.back": "key.keyboard.f24"})
        self.assertEqual(other["keys"], {"key.jump": "key.keyboard.o"})

    def test_new_pack_gets_the_options_version(self):
        a = instances.create("A", "26.2")
        with open(os.path.join(a.folder, "options.txt"), "w") as f:
            f.write("version:4700\nfov:0.5\n")
        shared.keybinds_out(a)
        b = instances.create("B", "26.3")
        shared.keybinds_in(b)
        with open(os.path.join(b.folder, "options.txt")) as f:
            self.assertEqual(f.read(), "version:4700\nfov:0.5\n")

    def test_always_starts_fullscreen(self):
        a = instances.create("A", "1.21.11")
        shared.fullscreen_by_default(a)
        path = os.path.join(a.folder, "options.txt")
        with open(path) as f:
            self.assertIn("fullscreen:true", f.read())
        with open(path, "w") as f:
            f.write("fullscreen:false\n")
        shared.fullscreen_by_default(a)
        with open(path) as f:
            self.assertEqual(f.read(), "fullscreen:true\n")

    def test_resource_packs_and_shaders_are_shared(self):
        a = instances.create("A", "1.21.11", "fabric")
        b = instances.create("B", "26.2")
        folder = a.content_folder("resourcepack")
        with open(os.path.join(folder, "Faithful.zip"), "w") as f:
            f.write("x")
        a.remember("resourcepack", "Faithful.zip", name="Faithful 32x", source="modrinth", projectId="abc")
        [m] = b.content("resourcepack")
        self.assertEqual(m["name"], "Faithful 32x")
        b.set_disabled("resourcepack", "Faithful.zip", True)
        self.assertTrue(a.content("resourcepack")[0]["disabled"])

    def test_texture_packs_turn_on_once(self):
        a = instances.create("A", "1.21.11")
        with open(os.path.join(a.content_folder("resourcepack"), "Faithful.zip"), "w") as f:
            f.write("x")
        with open(os.path.join(a.folder, "options.txt"), "w") as f:
            f.write('fov:0.5\nresourcePacks:["vanilla","fabric"]\n')
        shared.resource_packs_on(a)
        path = os.path.join(a.folder, "options.txt")
        with open(path) as f:
            self.assertIn('resourcePacks:["vanilla","fabric","file/Faithful.zip"]', f.read())
        with open(path, "w") as f:
            f.write('resourcePacks:["vanilla"]\n')  # the player turned it off in the game
        shared.resource_packs_on(a)
        with open(path) as f:
            self.assertEqual(f.read(), 'resourcePacks:["vanilla"]\n')

    def test_no_iris_without_shaders(self):
        from mcos_launcher import content
        a = instances.create("A", "1.21.11", "fabric")
        self.assertEqual(content.ensure_iris(a), [])


if __name__ == "__main__":
    unittest.main()
