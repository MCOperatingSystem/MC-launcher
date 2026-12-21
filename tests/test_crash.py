import unittest

import helpers  # noqa: F401
from mcos_launcher import crash, instances


class CrashTest(helpers.TempHome):
    def setUp(self):
        super().setUp()
        self.pack = instances.create("Crashy", "1.21.11", "fabric", "0.17.3")

    def kinds(self, latest=None, crash_text=None, **kw):
        return [(p.kind, p.mod, p.other) for p in
                crash.diagnose(self.pack, {"latest": latest, "crash": crash_text, "prism": None}, **kw)]

    def test_missing_fabric_dependency(self):
        log = ("net.fabricmc.loader.impl.FormattedException: Some of your mods are incompatible\n"
               " - Mod 'Mod Menu' (modmenu) 17.0.1 requires any version of fabric-api, which is missing!\n")
        self.assertIn(("missing_mod", "modmenu", "fabric-api"), self.kinds(log))

    def test_out_of_memory(self):
        self.assertIn(("out_of_memory", None, None),
                      self.kinds("Exception: java.lang.OutOfMemoryError: Java heap space\n"))

    def test_nothing_found_in_a_clean_log(self):
        self.assertEqual(self.kinds("[Render thread/INFO]: Stopping!\n"), [])

    def test_quiet_crash_before_the_window(self):
        logs = {"latest": "[main/INFO]: Loading Minecraft 26.3\n[main/ERROR]: Failed to start: java.lang.IllegalStateException: "
                          "GLFW error 65542\n\tat net.minecraft.Main.main(Main.java:1)\n", "crash": None,
                "prism": None}
        self.assertTrue(crash.crashed(logs))
        [p] = crash.diagnose(self.pack, logs)
        self.assertIn("GLFW error", p.log)

    def test_normal_quit_is_not_a_crash(self):
        logs = {"latest": "[Render thread/INFO]: Sound engine started\n[Render thread/INFO]: Stopping!\n",
                "crash": None, "prism": "Process exited with code 0"}
        self.assertFalse(crash.crashed(logs))

    def test_prism_says_it_crashed(self):
        self.assertTrue(crash.crashed({"latest": "Sound engine started", "crash": None, "prism": "Game crashed."}))

    def test_titles_are_plain_words(self):
        for kind in ("missing_mod", "out_of_memory", "java_too_old", "mod_crashed", "unknown"):
            p = crash.Problem(kind, "modmenu", "Mod Menu", other="fabric-api", java=21)
            self.assertTrue(p.title())
            self.assertTrue(p.explanation())


if __name__ == "__main__":
    unittest.main()
