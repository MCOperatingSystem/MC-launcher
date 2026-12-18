/*
 * ATLauncher - https://github.com/ATLauncher/ATLauncher
 * Copyright (C) 2013-2022 ATLauncher
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program. If not, see <http://www.gnu.org/licenses/>.
 */
package com.atlauncher.crash;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

public class CrashDiagnosisTest {
    private static CrashLogs latestLog(String text) {
        CrashLogs logs = new CrashLogs();
        logs.latestLog = text;
        return logs;
    }

    private static Problem find(List<Problem> problems, Problem.Kind kind) {
        for (Problem problem : problems) {
            if (problem.kind == kind) {
                return problem;
            }
        }
        throw new AssertionError("no " + kind + " in " + problems);
    }

    @Test
    public void fabricDependencyProblems() {
        String log = "[12:00:00] [main/ERROR]: Incompatible mods found!\n"
                + "net.fabricmc.loader.impl.FormattedException: Some of your mods are incompatible with the game or"
                + " each other!\n"
                + "A potential solution has been determined, this may resolve your problem:\n"
                + "\t - Install fabric-api, any version.\n"
                + "More details:\n"
                + "\t - Mod 'Sodium Extra' (sodium-extra) 0.5.1+mc1.20.1 requires any version of fabric-api, which is"
                + " missing!\n"
                + "\t - Mod 'Iris' (iris) 1.6.4 requires version 0.5.0 or later of mod 'Sodium' (sodium), but only the"
                + " wrong version is present: 0.4.10!\n"
                + "\t - Mod 'Some Mod' (somemod) 1.0 requires version 1.20.4 of 'Minecraft' (minecraft), but only the"
                + " wrong version is present: 1.20.1!\n"
                + "\t - Mod 'Big' (big) 2.0 requires version 0.15.0 or later of 'Fabric Loader' (fabricloader), but"
                + " only the wrong version is present: 0.14.21!\n"
                + "\t - Mod 'J' (j) 1 requires version 21 or later of 'OpenJDK 64-Bit Server VM' (java), but only the"
                + " wrong version is present: 17!\n"
                + "\t - Mod 'A' (a) 1 is incompatible with any version of mod 'B' (b), yet a conflicting version is"
                + " present: 2!\n";
        CrashLogs logs = latestLog(log);
        assertTrue(logs.crashed());
        List<Problem> problems = CrashDiagnosis.diagnose(logs, Collections.emptyList());

        Problem missing = find(problems, Problem.Kind.MISSING_MOD);
        assertEquals("sodium-extra", missing.modId);
        assertEquals("fabric-api", missing.otherId);
        assertEquals("Sodium Extra needs Fabric API, which isn't installed.", missing.title());

        Problem version = find(problems, Problem.Kind.MOD_NEEDS_OTHER_VERSION);
        assertEquals("iris", version.modId);
        assertEquals("sodium", version.otherId);
        assertEquals("version 0.5.0 or later", version.versionNeeded);

        assertEquals("somemod", find(problems, Problem.Kind.WRONG_MINECRAFT).modId);
        assertEquals("big", find(problems, Problem.Kind.OLD_LOADER).modId);
        assertEquals(21, find(problems, Problem.Kind.JAVA_TOO_OLD).javaVersion);
        Problem incompatible = find(problems, Problem.Kind.INCOMPATIBLE);
        assertEquals("a", incompatible.modId);
        assertEquals("b", incompatible.otherId);
        assertEquals(6, problems.size());
    }

    @Test
    public void oldFabricMissingMod() {
        List<Problem> problems = CrashDiagnosis.diagnose(latestLog(
                "net.fabricmc.loader.discovery.ModResolutionException: Could not find required mod: "
                        + "sodium-extra requires {sodium @ [>=0.4.0]}\n"),
                Collections.emptyList());
        Problem missing = find(problems, Problem.Kind.MISSING_MOD);
        assertEquals("sodium", missing.otherId);
        assertEquals("version 0.4.0 or later", missing.versionNeeded);
    }

    @Test
    public void forgeMissingDependency() {
        List<Problem> problems = CrashDiagnosis.diagnose(latestLog(
                "[main/ERROR] [ne.mi.fm.lo.ModSorter/LOADING]: Missing or unsupported mandatory dependencies:\n"
                        + "\tMod ID: 'architectury', Requested by: 'roughlyenoughitems', Expected range: '[9.1.12,)',"
                        + " Actual version: '[MISSING]'\n"
                        + "\tMod ID: 'minecraft', Requested by: 'create', Expected range: '[1.20.1,1.20.2)', Actual"
                        + " version: '1.19.2'\n"),
                Collections.emptyList());
        Problem missing = find(problems, Problem.Kind.MISSING_MOD);
        assertEquals("roughlyenoughitems", missing.modId);
        assertEquals("architectury", missing.otherId);
        assertEquals("Roughly Enough Items needs Architectury API, which isn't installed.", missing.title());
        assertEquals("version 9.1.12 or later", missing.versionNeeded);
        assertEquals("create", find(problems, Problem.Kind.WRONG_MINECRAFT).modId);
    }

    @Test
    public void javaAndMemory() {
        List<Problem> problems = CrashDiagnosis.diagnose(latestLog("Exception in thread \"main\" "
                + "java.lang.UnsupportedClassVersionError: net/minecraft/client/main/Main has been compiled by a more"
                + " recent version of the Java Runtime (class file version 65.0), this version of the Java Runtime "
                + "only recognizes class file versions up to 61.0\n"), Collections.emptyList());
        assertEquals(21, find(problems, Problem.Kind.JAVA_TOO_OLD).javaVersion);

        problems = CrashDiagnosis.diagnose(latestLog("---- Minecraft Crash Report ----\n"
                + "Description: Unexpected error\n\njava.lang.OutOfMemoryError: Java heap space\n"),
                Collections.emptyList());
        assertEquals(Problem.Kind.OUT_OF_MEMORY, problems.get(0).kind);

        problems = CrashDiagnosis.diagnose(latestLog("Error occurred during initialization of VM\n"
                + "Could not reserve enough space for object heap\n"), Collections.emptyList());
        assertEquals(Problem.Kind.TOO_MUCH_MEMORY, problems.get(0).kind);
    }

    @Test
    public void brokenConfig() {
        List<Problem> problems = CrashDiagnosis.diagnose(latestLog(
                "[Render thread/ERROR]: Failed to load config file config/sodium-options.json\n"
                        + "com.google.gson.JsonSyntaxException: com.google.gson.stream.MalformedJsonException:"
                        + " Unterminated object at line 3\n"
                        + "[main/WARN]: Configuration file config/forge-client.toml is not correct. Correcting\n"),
                Collections.emptyList());
        assertEquals(1, problems.size());
        assertEquals("config/sodium-options.json", problems.get(0).file);
    }

    @Test
    public void blamesTheModInTheStackTrace() {
        ModJar sodium = new ModJar(Paths.get("mods/sodium.jar"), "sodium", "Sodium", "0.5");
        sodium.packages.add("me.jellysquid.mods.sodium.client.render");
        ModJar other = new ModJar(Paths.get("mods/other.jar"), "other", "Other", "1");
        other.packages.add("com.example.other");
        List<ModJar> mods = Arrays.asList(other, sodium);

        CrashLogs logs = new CrashLogs();
        logs.crashReport = "---- Minecraft Crash Report ----\n"
                + "Description: Rendering overlay\n\n"
                + "java.lang.NullPointerException: Cannot invoke \"Object.hashCode()\" because \"key\" is null\n"
                + "\tat java.base/java.util.HashMap.get(HashMap.java:556)\n"
                + "\tat net.minecraft.class_123.method_1(class_123.java:10)\n"
                + "\tat me.jellysquid.mods.sodium.client.render.Renderer.draw(Renderer.java:42)\n"
                + "\tat com.example.other.Thing.run(Thing.java:1)\n"
                + "\nA detailed walkthrough of the error, its code path and all known details is as follows:\n";
        List<Problem> problems = CrashDiagnosis.diagnose(logs, mods);
        assertEquals(Problem.Kind.MOD_CRASHED, problems.get(0).kind);
        assertEquals("sodium", problems.get(0).modId);
        assertEquals("Sodium crashed the game.", problems.get(0).title());
    }

    @Test
    public void blamesTheModOfAMixinHandler() {
        CrashLogs logs = new CrashLogs();
        logs.crashReport = "Description: Ticking entity\n\njava.lang.IllegalStateException: oops\n"
                + "\tat net.minecraft.class_1297.handler$zza000$coolmod$onTick(class_1297.java:5000)\n"
                + "\tat net.minecraft.class_1297.method_5773(class_1297.java:400)\n";
        List<Problem> problems = CrashDiagnosis.diagnose(logs, new ArrayList<>());
        assertEquals("coolmod", problems.get(0).modId);
    }

    @Test
    public void mixinFailureNamesTheMod() {
        List<Problem> problems = CrashDiagnosis.diagnose(latestLog(
                "org.spongepowered.asm.mixin.transformer.throwables.MixinTransformerError: An unexpected critical "
                        + "error was encountered\nCaused by: org.spongepowered.asm.mixin.throwables.MixinApplyError: "
                        + "Mixin [badmod.mixins.json:WorldMixin] from mod badmod failed injection check\n"),
                Collections.emptyList());
        assertEquals("badmod", find(problems, Problem.Kind.MOD_CRASHED).modId);
    }

    @Test
    public void unknownCrashSaysWhatTheReportSays() {
        CrashLogs logs = new CrashLogs();
        logs.crashReport = "---- Minecraft Crash Report ----\nDescription: Manually triggered debug crash\n\n"
                + "java.lang.Throwable: Manually triggered debug crash\n\tat net.minecraft.class_1.a(class_1.java:1)\n";
        List<Problem> problems = CrashDiagnosis.diagnose(logs, Collections.emptyList());
        assertEquals(Problem.Kind.UNKNOWN, problems.get(0).kind);
        assertTrue(problems.get(0).explanation().contains("Manually triggered debug crash"));
    }

    @Test
    public void normalQuitIsNotACrash() {
        assertFalse(latestLog("[Render thread/INFO]: Stopping!\n").crashed());
        assertTrue(latestLog("[Render thread/ERROR]: Something bad\n\tat a.b.C.d(C.java:1)\n").crashed());
    }

    @Test
    public void errorsBeforeANormalQuitAreNotACrash() {
        assertFalse(latestLog("[12:00:00] [Render thread/ERROR]: Mixin apply for mod x failed x.mixins.json\n"
                + "java.lang.OutOfMemoryError: in a worker\n\tat a.b.C.d(C.java:1)\n"
                + "[12:05:00] [Render thread/INFO]: Stopping!\n").crashed());
    }

    @Test
    public void javaFallingOverWhileClosingIsNotACrash() {
        CrashLogs logs = latestLog("[12:05:00] [Render thread/INFO]: Stopping!\n");
        logs.javaCrash = "# A fatal error has been detected by the Java Runtime Environment:\n# SIGSEGV";
        assertFalse(logs.crashed());
        logs.latestLog = "[12:05:00] [Render thread/INFO]: Loaded 12 recipes\n";
        assertTrue(logs.crashed());
    }

    @Test
    public void gameClosedFromOutsideIsNotACrash() {
        // an error mid-game, then normal lines, then the game was ended (logging out, closed by the system)
        assertFalse(latestLog("[12:00:00] [Worker-Main-3/ERROR]: Failed to load texture\n"
                + "java.io.IOException: missing\n\tat a.b.C.d(C.java:1)\n"
                + "[12:01:00] [Render thread/INFO]: Saving chunks for level 'x'\n").crashed());
        assertTrue(latestLog("[12:01:00] [Render thread/INFO]: Saving\n"
                + "[12:01:01] [Render thread/FATAL]: Unreported exception thrown!\n").crashed());
    }

    @Test
    public void serverOnlyCrashReportWithNormalQuitIsNotACrash() {
        CrashLogs logs = latestLog("[12:05:00] [Render thread/INFO]: Stopping!\n");
        logs.crashReport = "---- Minecraft Crash Report ----\n-- Head --\nThread: Server thread\n";
        logs.crashReportFile = java.nio.file.Paths.get("crash-reports", "crash-2026-12-18_10.00.00-server.txt");
        assertFalse(logs.crashed());
        logs.crashReportFile = java.nio.file.Paths.get("crash-reports", "crash-2026-12-18_10.00.00-client.txt");
        logs.crashReport = "---- Minecraft Crash Report ----\n-- Head --\nThread: Render thread\n";
        assertTrue(logs.crashed());
    }

    @Test
    public void graphicsDriver() {
        List<Problem> problems = CrashDiagnosis.diagnose(
                latestLog("[Render thread/ERROR]: GLFW error 65542: GLX: No GLXFBConfigs returned\n"
                        + "java.lang.IllegalStateException: GLFW error before init: Failed to create the GLFW window\n"),
                Collections.emptyList());
        assertEquals(Problem.Kind.GRAPHICS, problems.get(0).kind);
    }

    @Test
    public void projectNamesMatchModIds() {
        assertTrue(KnownMods.sameMod("architectury-api", "architectury", null));
        assertTrue(KnownMods.sameMod("Cloth Config API", "cloth-config", null));
        assertFalse(KnownMods.sameMod("sodium-extra", "sodium", "Sodium"));
        assertEquals("fabric-api", KnownMods.slugs("fabric").get(0));
    }

    @Test
    public void readsModJarsAndFindsTheRunsCrashReport(@TempDir Path dir) throws Exception {
        Path mods = Files.createDirectories(dir.resolve("mods"));
        try (ZipOutputStream zip = new ZipOutputStream(Files.newOutputStream(mods.resolve("cool.jar")))) {
            zip.putNextEntry(new ZipEntry("fabric.mod.json"));
            zip.write(("{\"schemaVersion\":1,\"id\":\"coolmod\",\"name\":\"Cool Mod\",\"version\":\"1.2\","
                    + "\"provides\":[\"cool\"]}").getBytes(StandardCharsets.UTF_8));
            zip.putNextEntry(new ZipEntry("com/example/cool/Thing.class"));
            zip.write(new byte[] { 1 });
        }
        Files.write(mods.resolve("notamod.jar"), new byte[] { 1, 2, 3 });
        List<ModJar> found = ModJar.scan(mods);
        assertEquals(1, found.size());
        assertEquals("Cool Mod", found.get(0).name);
        assertTrue(found.get(0).hasId("cool"));
        assertTrue(found.get(0).packages.contains("com.example.cool"));

        Path reports = Files.createDirectories(dir.resolve("crash-reports"));
        Path old = reports.resolve("crash-old.txt");
        Files.write(old, "old".getBytes(StandardCharsets.UTF_8));
        Files.setLastModifiedTime(old, java.nio.file.attribute.FileTime.fromMillis(1000));
        assertFalse(CrashLogs.collect(dir, System.currentTimeMillis(), null).crashed());
        Files.write(reports.resolve("crash-new.txt"), "Description: boom".getBytes(StandardCharsets.UTF_8));
        CrashLogs logs = CrashLogs.collect(dir, System.currentTimeMillis() - 1000, null);
        assertTrue(logs.crashed());
        assertEquals("crash-new.txt", logs.mainFile().getFileName().toString());
    }
}
