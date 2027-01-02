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

    OPEN = "[12:00:00] [Render thread/INFO]: Sound engine started\n"
    QUIT = OPEN + "[12:05:00] [Render thread/INFO]: Stopping!\n"

    def ended(self, latest=OPEN, report=None, code=None, oom=False, shared=False, prism="Game crashed."):
        return crash.crashed({"latest": latest, "crash": report, "prism": prism,
                              "ending": {"code": code, "out_of_memory": oom, "shared": shared}})

    def test_trouble_while_quitting_is_not_a_crash(self):
        watchdog = "---- Minecraft Crash Report ----\nDescription: Client shutdown\n"
        self.assertFalse(self.ended(self.QUIT, watchdog, 248))  # Minecraft's own "took too long to quit"
        self.assertFalse(self.ended(self.QUIT, watchdog))
        self.assertFalse(self.ended(self.QUIT, watchdog, 248, shared=True))
        self.assertFalse(self.ended(self.QUIT, "# A fatal error has been detected by the Java Runtime", 134))
        self.assertFalse(self.ended(self.QUIT, None, 1))
        self.assertTrue(self.ended(self.QUIT, "Description: Exception in server tick loop\n", 255))

    def test_killed_by_the_player_is_not_a_crash(self):
        for code in (137, 143):
            self.assertFalse(self.ended(code=code))
            self.assertFalse(self.ended("[main/ERROR]: Error reading something\n", code=code))  # while it was starting
        self.assertTrue(self.ended(code=137, oom=True))
        self.assertTrue(self.ended(report="Description: Unexpected error\n", code=137))  # it had crashed and hung

    def test_real_crashes_are_still_crashes(self):
        self.assertTrue(self.ended(report="Description: Unexpected error\n", code=255))
        self.assertTrue(self.ended(code=134))  # the graphics driver, without a word
        self.assertTrue(self.ended(code=1))
        self.assertTrue(self.ended("[main/WARN]: Failed to create window: no OpenGL\n", code=0, prism=""))

    def test_mod_warnings_in_a_game_that_ran_are_not_a_crash(self):
        log = "[main/WARN]: Mixin apply for mod sodium failed sodium.json:X\n" + self.OPEN
        self.assertFalse(self.ended(log, code=0))
        self.assertFalse(self.ended(log, prism=""))

    def test_prism_says_it_crashed(self):
        self.assertTrue(crash.crashed({"latest": "Sound engine started", "crash": None, "prism": "Game crashed."}))

    def test_titles_are_plain_words(self):
        for kind in ("missing_mod", "out_of_memory", "java_too_old", "mod_crashed", "unknown"):
            p = crash.Problem(kind, "modmenu", "Mod Menu", other="fabric-api", java=21)
            self.assertTrue(p.title())
            self.assertTrue(p.explanation())


if __name__ == "__main__":
    unittest.main()
