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
package com.atlauncher.prism;

import java.io.File;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Consumer;
import java.util.regex.Pattern;
import java.util.stream.Stream;

/**
 * Starts a game folder through Prism Launcher where nobody can see it (on a virtual screen, Xvfb), offline, and
 * watches its log to tell if it works: it must reach the title screen, and join a world if one is given, without
 * crashing. Used by the Minecraft updater before it keeps any update.
 *
 * Prism runs from its own data folder (--dir), so it never touches the real Prism window, instances or settings: the
 * downloaded game files, libraries and Java are shared through links, the settings and accounts are copies.
 */
public final class PrismSmokeTest {
    public enum Outcome {
        /** Reached the title screen (and the world, if asked) without crashing. */
        WORKS,
        /** The game crashed or closed by itself. */
        CRASHED,
        /** Couldn't be tested (no Prism, no account, no Xvfb, the game never started...): nothing is known. */
        NOT_TESTED
    }

    public static final class Result {
        public final Outcome outcome;
        public final String detail;

        Result(Outcome outcome, String detail) {
            this.outcome = outcome;
            this.detail = detail;
        }

        @Override
        public String toString() {
            return outcome + ": " + detail;
        }
    }

    /** Lines Minecraft logs once its resources are loaded, i.e. at the title screen (1.6 up to now). */
    static final Pattern TITLE_SCREEN = Pattern.compile(
            "Sound engine started|OpenAL initialized|Created: \\d+x\\d+x\\d+ minecraft:textures/atlas/");
    /** The integrated server logs this when the player is in the world. */
    static final Pattern IN_WORLD = Pattern.compile("\\[Server thread/INFO\\].*joined the game|\\bjoined the game\\b");
    static final Pattern CRASHED = Pattern.compile(
            "---- Minecraft Crash Report ----|#@!@# Game crashed!|Game crashed! Crash report saved to|"
                    + "net\\.fabricmc\\.loader\\.impl\\.FormattedException|Incompatible mods found!|"
                    + "Mixin apply for mod .* failed|Missing or unsupported mandatory dependencies");

    /** Prism's folders that are only downloads, shared with the test instead of copied. */
    private static final List<String> SHARED = Arrays.asList("libraries", "assets", "meta", "java", "cache",
            "translations", "themes", "iconthemes", "icons", "catpacks");

    static final String PLAYER = "MCOSTest";

    private final PrismInstall prism;
    private final Path root;
    private final Consumer<String> log;

    /** Up to the title screen: the first start of a new Minecraft version downloads it, with software rendering. */
    long titleTimeoutMs = 25 * 60 * 1000L;
    long worldTimeoutMs = 6 * 60 * 1000L;
    /** How long it must keep running at the title screen / in the world. */
    long settleMs = 30 * 1000L;

    /**
     * @param root a folder the test may delete and fill (Prism's data folder for the test)
     */
    public PrismSmokeTest(PrismInstall prism, Path root, Consumer<String> log) {
        this.prism = prism;
        this.root = root;
        this.log = log;
    }

    /**
     * @param spec the game folder to test, and the versions to test it with
     * @param world a world folder name in the game folder's saves to join, or null for the title screen only
     */
    public Result run(PrismInstance.Spec spec, String world) {
        if (prism == null) {
            return new Result(Outcome.NOT_TESTED, "Prism Launcher isn't installed");
        }
        if (!prism.isSetUp()) {
            return new Result(Outcome.NOT_TESTED,
                    "Prism Launcher hasn't been set up yet: open it once and sign in to a Microsoft account");
        }
        Path xvfbRun = PrismInstall.onPath("xvfb-run");
        if (xvfbRun == null) {
            return new Result(Outcome.NOT_TESTED, "xvfb-run isn't installed (package xorg-x11-server-Xvfb)");
        }
        if (PrismInstall.onPath("setsid") == null) {
            return new Result(Outcome.NOT_TESTED, "setsid isn't installed");
        }

        String id = "mcos-test";
        try {
            prepareRoot();
            spec.account = prism.playableAccount(); // so Prism never asks which account to use
            PrismInstance.write(root.resolve("instances").resolve(id), spec);
            Path logs = spec.gameDir.resolve("logs");
            Files.deleteIfExists(logs.resolve("latest.log"));
        } catch (IOException e) {
            return new Result(Outcome.NOT_TESTED, "couldn't prepare the test: " + e.getMessage());
        }

        List<String> prismArgs = new ArrayList<>(prism.command);
        prismArgs.addAll(Arrays.asList("--dir", root.toString(), "--launch", id, "--offline", PLAYER));
        if (world != null) {
            prismArgs.addAll(Arrays.asList("--world", world));
        }

        Path pidFile = root.resolve("test.pid");
        StringBuilder script = new StringBuilder("echo $$ > ").append(sh(pidFile.toString())).append("; exec ")
                .append(sh(xvfbRun.toString())).append(" -a -s '-screen 0 1280x720x24 -nolisten tcp'");
        for (String arg : prismArgs) {
            script.append(' ').append(sh(arg));
        }

        ProcessBuilder builder = new ProcessBuilder("setsid", "-w", "sh", "-c", script.toString());
        Map<String, String> env = builder.environment();
        env.remove("WAYLAND_DISPLAY");
        env.put("QT_QPA_PLATFORM", "offscreen"); // Prism's own windows and dialogs stay invisible too
        env.put("LIBGL_ALWAYS_SOFTWARE", "1"); // the virtual screen has no GPU
        env.put("__GLX_VENDOR_LIBRARY_NAME", "mesa");
        env.put("SDL_AUDIODRIVER", "dummy");
        builder.redirectErrorStream(true);
        builder.redirectOutput(root.resolve("prism-output.log").toFile());

        Process process;
        try {
            Files.deleteIfExists(pidFile);
            process = builder.start();
        } catch (IOException e) {
            return new Result(Outcome.NOT_TESTED, "couldn't start Prism Launcher: " + e.getMessage());
        }

        try {
            return watch(process, spec.gameDir, world != null);
        } finally {
            stop(process, pidFile);
        }
    }

    private Result watch(Process process, Path gameDir, boolean joinWorld) {
        Path latestLog = gameDir.resolve("logs").resolve("latest.log");
        Path crashReports = gameDir.resolve("crash-reports");
        long started = System.currentTimeMillis();
        long titleAt = -1;
        long worldAt = -1;
        boolean worldGivenUp = false;
        long logRead = 0;
        StringBuilder carry = new StringBuilder();

        while (true) {
            sleep(2000);
            long now = System.currentTimeMillis();

            String crash = newestCrashReport(crashReports);
            if (crash != null) {
                return new Result(Outcome.CRASHED, "the game crashed (crash-reports/" + crash + ")");
            }

            if (Files.exists(latestLog)) {
                try (RandomAccessFile file = new RandomAccessFile(latestLog.toFile(), "r")) {
                    if (file.length() < logRead) {
                        logRead = 0;
                    }
                    file.seek(logRead);
                    byte[] bytes = new byte[(int) Math.min(file.length() - logRead, 8 * 1024 * 1024)];
                    file.readFully(bytes);
                    logRead += bytes.length;
                    carry.append(new String(bytes, StandardCharsets.UTF_8));
                } catch (IOException e) {
                    // being rotated; try again next time
                }
                int lastNewline = carry.lastIndexOf("\n");
                if (lastNewline >= 0) {
                    String text = carry.substring(0, lastNewline);
                    carry.delete(0, lastNewline + 1);
                    for (String line : text.split("\n")) {
                        if (CRASHED.matcher(line).find()) {
                            return new Result(Outcome.CRASHED, "the game crashed: " + line.trim());
                        }
                        if (titleAt < 0 && TITLE_SCREEN.matcher(line).find()) {
                            titleAt = now;
                            log.accept("  reached the title screen");
                        }
                        if (worldAt < 0 && IN_WORLD.matcher(line).find()) {
                            worldAt = now;
                            log.accept("  joined the world");
                        }
                    }
                }
            }

            if (!process.isAlive()) {
                if (titleAt < 0 && !Files.exists(latestLog)) {
                    return new Result(Outcome.NOT_TESTED, "Prism Launcher stopped before the game started"
                            + prismHint());
                }
                return new Result(Outcome.CRASHED, "the game closed by itself (exit code " + process.exitValue()
                        + ")");
            }

            if (titleAt < 0) {
                if (now - started > titleTimeoutMs) {
                    return Files.exists(latestLog)
                            ? new Result(Outcome.CRASHED, "the game didn't reach the title screen in "
                                    + titleTimeoutMs / 60000 + " minutes")
                            : new Result(Outcome.NOT_TESTED, "the game never started" + prismHint());
                }
                continue;
            }

            if (joinWorld && worldAt < 0 && !worldGivenUp) {
                if (now - titleAt > worldTimeoutMs) {
                    // a question screen (like "this world uses experimental settings") can stop it from opening
                    // the world: that isn't a crash, so the title screen test counts
                    log.accept("  didn't get into the world (no crash); counting the title screen test");
                    worldGivenUp = true;
                }
                continue;
            }

            long since = worldAt >= 0 ? worldAt : titleAt;
            if (now - since >= settleMs) {
                return new Result(Outcome.WORKS, worldAt >= 0 ? "reached the title screen and played the world"
                        : "reached the title screen");
            }
        }
    }

    private String prismHint() {
        try {
            List<String> lines = Files.readAllLines(root.resolve("prism-output.log"), StandardCharsets.ISO_8859_1);
            for (int i = lines.size() - 1; i >= 0 && i >= lines.size() - 40; i--) {
                String line = lines.get(i);
                if (line.contains("Critical") || line.contains("Warning") || line.contains("rror")) {
                    return " (" + line.trim() + ")";
                }
            }
        } catch (IOException ignored) {
            // no output
        }
        return "";
    }

    private static String newestCrashReport(Path dir) {
        if (!Files.isDirectory(dir)) {
            return null;
        }
        try (Stream<Path> files = Files.list(dir)) {
            return files.map(p -> p.getFileName().toString()).filter(n -> n.endsWith(".txt")).findFirst()
                    .orElse(null);
        } catch (IOException e) {
            return null;
        }
    }

    /**
     * Fills the test's Prism folder: links to the shared downloads, copies of the settings (without anything that
     * would show a window or run the user's commands) and accounts.
     */
    private void prepareRoot() throws IOException {
        Files.createDirectories(root);
        deleteTree(root.resolve("instances"));
        deleteTree(root.resolve("logs"));
        Files.createDirectories(root.resolve("instances"));

        for (String name : SHARED) {
            Path target = prism.dataDir.resolve(name);
            Path link = root.resolve(name);
            Files.createDirectories(target);
            if (Files.isSymbolicLink(link) || !Files.exists(link)) {
                Files.deleteIfExists(link);
                Files.createSymbolicLink(link, target);
            }
        }

        Files.copy(prism.dataDir.resolve("accounts.json"), root.resolve("accounts.json"),
                java.nio.file.StandardCopyOption.REPLACE_EXISTING);

        Map<String, String> settings = new LinkedHashMap<>();
        settings.put("InstanceDir", "instances");
        settings.putAll(PrismBridge.noQuestions(PrismInstance.readLines(prism.dataDir.resolve("prismlauncher.cfg"))));
        settings.put("ShowConsole", "false");
        settings.put("ShowConsoleOnError", "false");
        settings.put("AutoCloseConsole", "false");
        settings.put("CloseAfterLaunch", "false");
        settings.put("QuitAfterGameStop", "true");
        settings.put("EnableFeralGamemode", "false");
        settings.put("EnableMangoHud", "false");
        settings.put("UseDiscreteGpu", "false");
        settings.put("UseZink", "false");
        settings.put("UseNativeGLFW", "false");
        settings.put("UseNativeOpenAL", "false");
        // the user's own commands (like the shared keybinds sync) must not run on test copies
        settings.put("PreLaunchCommand", null);
        settings.put("PostExitCommand", null);
        settings.put("WrapperCommand", null);
        settings.put("UseCommands", null);
        Path cfg = root.resolve("prismlauncher.cfg");
        Files.write(cfg, IniFile.set(PrismInstance.readLines(prism.dataDir.resolve("prismlauncher.cfg")), "General",
                settings));
    }

    private static void stop(Process process, Path pidFile) {
        String pgid = null;
        try {
            pgid = new String(Files.readAllBytes(pidFile), StandardCharsets.US_ASCII).trim();
        } catch (IOException ignored) {
            // never started
        }
        if (pgid != null && pgid.matches("\\d+")) {
            // the whole group: setsid, xvfb-run, Xvfb, Prism and the game
            kill("-TERM", pgid);
            for (int i = 0; i < 20 && process.isAlive(); i++) {
                sleep(500);
            }
            kill("-KILL", pgid);
        }
        process.destroyForcibly();
    }

    private static void kill(String signal, String pgid) {
        try {
            new ProcessBuilder("kill", signal, "--", "-" + pgid).redirectErrorStream(true)
                    .redirectOutput(new File("/dev/null")).start().waitFor();
        } catch (IOException | InterruptedException ignored) {
            // already gone
        }
    }

    public static void deleteTree(Path path) throws IOException {
        if (!Files.exists(path, java.nio.file.LinkOption.NOFOLLOW_LINKS)) {
            return;
        }
        if (Files.isDirectory(path, java.nio.file.LinkOption.NOFOLLOW_LINKS)) {
            try (Stream<Path> children = Files.list(path)) {
                for (Path child : (Iterable<Path>) children::iterator) {
                    deleteTree(child);
                }
            }
        }
        Files.delete(path);
    }

    /**
     * Deletes a file or folder (links are removed, not followed), ignoring errors.
     */
    public static void deleteTreeQuietly(Path path) {
        try {
            deleteTree(path);
        } catch (IOException ignored) {
            // left for next time
        }
    }

    private static String sh(String value) {
        return "'" + value.replace("'", "'\\''") + "'";
    }

    private static void sleep(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
