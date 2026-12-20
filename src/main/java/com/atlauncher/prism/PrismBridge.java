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

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;

import com.atlauncher.modpackupdates.InstanceSnapshot;

/**
 * MC OS: the launcher's Play button hands the instance to Prism Launcher. The instance stays the launcher's (its
 * folder is the game folder); Prism gets an instance named "mcos-FOLDER" that links to it, and starts the game with
 * its own Microsoft sign-in. Prism itself is never seen: no window, no console, no tray icon.
 */
public final class PrismBridge {
    private PrismBridge() {
    }

    /**
     * @return if Play should go through Prism: on Linux, with Prism installed, unless turned off with
     *         -Dmcos.playWithPrism=false or MCOS_PLAY_WITH_PRISM=0
     */
    public static boolean enabled() {
        if ("false".equalsIgnoreCase(System.getProperty("mcos.playWithPrism"))
                || "0".equals(System.getenv("MCOS_PLAY_WITH_PRISM"))) {
            return false;
        }
        return PrismInstall.find() != null;
    }

    public static String prismId(Path launcherInstanceDir) {
        String name = launcherInstanceDir.getFileName().toString().replaceAll("[^A-Za-z0-9._-]", "_");
        return "mcos-" + name;
    }

    public static PrismInstance.Spec spec(String name, String minecraftVersion, String loaderType,
            String loaderVersion, Integer maximumMemory, Path gameDir) {
        PrismInstance.Spec spec = new PrismInstance.Spec();
        spec.name = name;
        spec.minecraftVersion = minecraftVersion;
        spec.loaderType = loaderType == null ? null : loaderType.toLowerCase(Locale.ENGLISH).replace(" ", "");
        spec.loaderVersion = loaderVersion;
        spec.maximumMemory = maximumMemory;
        spec.gameDir = gameDir.toAbsolutePath();
        return spec;
    }

    public static PrismInstance.Spec spec(InstanceSnapshot instance) {
        PrismInstance.Spec spec = spec(instance.name, instance.minecraftVersion, instance.loaderType,
                instance.loaderVersion, instance.maximumMemory, instance.dir);
        spec.javaPath = instance.javaPath;
        return spec;
    }

    /**
     * Writes (or refreshes) the Prism copy of an instance.
     *
     * @return the Prism instance id
     */
    public static String mirror(PrismInstall prism, PrismInstance.Spec spec) throws IOException {
        String id = prismId(spec.gameDir);
        if (prism.flatpak) {
            allowFlatpakAccess(spec.gameDir);
        }
        PrismInstance.write(prism.instancesDir().resolve(id), spec);
        return id;
    }

    /**
     * Keeps Prism's copy of an instance up to date after the launcher changed it (mods, loader, memory), so Play
     * finds it ready. Mods aren't copied: Prism's instance links to the launcher's folder. Keeps the account Play
     * picked. Does nothing if Prism isn't installed or hasn't been set up yet (Play does that).
     */
    public static void sync(PrismInstance.Spec spec) throws IOException {
        PrismInstall prism = PrismInstall.find();
        if (prism == null || !Files.isRegularFile(prism.dataDir.resolve("prismlauncher.cfg"))) {
            return;
        }
        Path instanceDir = prism.instancesDir().resolve(prismId(spec.gameDir));
        if (prism.flatpak && !Files.isDirectory(instanceDir)) {
            allowFlatpakAccess(spec.gameDir);
        }
        PrismInstance.write(instanceDir, spec);
    }

    /**
     * Mirrors every instance of the launcher in this working directory into Prism.
     *
     * @return how many failed
     */
    public static int mirrorAll(Path workingDir, java.util.function.Consumer<String> out) throws IOException {
        PrismInstall prism = PrismInstall.find();
        if (prism == null) {
            out.accept("Prism Launcher isn't installed");
            return 1;
        }
        int failed = 0;
        for (InstanceSnapshot instance : InstanceSnapshot.readAll(workingDir.resolve("instances"))) {
            if (!PrismInstance.supportsLoader(instance.loaderType)) {
                continue;
            }
            try {
                out.accept(instance.name + " -> " + mirror(prism, spec(instance)));
            } catch (IOException e) {
                failed++;
                out.accept("Couldn't put " + instance.name + " into Prism Launcher: " + e.getMessage());
            }
        }
        return failed;
    }

    /** Thrown when Prism has to be set up (signed in) once before it can play anything. */
    public static final class NeedsSignInException extends IOException {
        NeedsSignInException() {
            super("Sign in to your Microsoft account in the window that just opened, then press Play again."
                    + " This is only needed once.");
        }
    }

    /**
     * Mirrors the instance and starts it in Prism, which stays invisible (no window, no console): only the game
     * shows. The one exception is the very first time, when Prism needs the player to sign in: then Prism's own
     * setup window is opened and {@link NeedsSignInException} is thrown.
     *
     * @param offlineName play offline with this name, or null to use Prism's account normally
     * @return the running launch; {@link Launch#waitForGame()} tells if the game really started
     */
    public static Launch play(PrismInstance.Spec spec, String offlineName) throws IOException {
        PrismInstall prism = PrismInstall.find();
        if (prism == null) {
            throw new IOException("Prism Launcher isn't installed");
        }
        Files.createDirectories(prism.dataDir);
        java.io.File log = prism.dataDir.resolve("mcos-play.log").toFile();

        if (!prism.isSetUp()) {
            mirror(prism, spec);
            new ProcessBuilder(prism.command).redirectErrorStream(true)
                    .redirectOutput(ProcessBuilder.Redirect.appendTo(log)).start();
            throw new NeedsSignInException();
        }
        String id = prismId(spec.gameDir);
        long running = gamePid(id, spec.gameDir);
        if (running > 0) {
            throw new AlreadyRunningException(running);
        }
        hideWindows(prism);
        stopHiddenPrisms();
        spec.account = prism.playableAccount();
        mirror(prism, spec);

        List<String> command = new ArrayList<>(prism.command);
        command.addAll(Arrays.asList("--launch", id));
        if (offlineName != null && !offlineName.isEmpty()) {
            command.addAll(Arrays.asList("--offline", offlineName));
        }
        long started = System.currentTimeMillis();
        return new Launch(prism, id, command, spec.gameDir, startHidden(command, prism), started);
    }

    static Process startHidden(List<String> command, PrismInstall prism) throws IOException {
        ProcessBuilder builder = new ProcessBuilder(command).redirectErrorStream(true)
                .redirectOutput(ProcessBuilder.Redirect.appendTo(prism.dataDir.resolve("mcos-play.log").toFile()));
        // Prism's windows and dialogs go nowhere; the game itself uses GLFW, which this doesn't touch
        builder.environment().put("QT_QPA_PLATFORM", "offscreen");
        return builder.start();
    }

    /** Thrown when this instance's game is already running (Play was pressed again). */
    public static final class AlreadyRunningException extends IOException {
        /** The game's process. */
        public final long pid;

        AlreadyRunningException(long pid) {
            super("Minecraft is still running for this instance (pid " + pid + ").");
            this.pid = pid;
        }
    }

    /** Ends a game that's still running (often one stuck while closing, with no window left). */
    public static void stopGame(long pid) {
        stopTree(pid);
        stopHiddenPrisms();
    }

    /**
     * @return the pid of the game started by Prism for this instance (found by its Prism instance folder in the
     *         command line, or by running in the game folder), or -1 if it isn't running
     */
    static long gamePid(String id, Path gameDir) {
        Path real = null;
        try {
            real = gameDir.toRealPath();
        } catch (IOException e) {
            // not there yet: only the command line can tell
        }
        String marker = "/instances/" + id + "/";
        for (long pid : Procs.all()) {
            // only a game Prism started (its launch entry point), and not one that already ended (zombie)
            String cmdline = String.join(" ", Procs.cmdline(pid));
            if (!cmdline.contains("org.prismlauncher.EntryPoint") || Procs.zombie(pid)) {
                continue;
            }
            if (cmdline.contains(marker)) {
                return pid;
            }
            if (real != null && real.equals(Procs.cwd(pid))) {
                return pid;
            }
        }
        return -1;
    }

    /** How a launch through Prism went. */
    public enum Outcome {
        /** The game is running. */
        STARTED,
        /** Prism stopped before the game started. */
        FAILED,
        /**
         * Prism was waiting for an answer nobody could see (most often: sign in again). It was stopped and opened
         * where the player can see it.
         */
        NEEDS_ANSWER
    }

    /** A game being started by an invisible Prism. */
    public static final class Launch {
        /** Without any download or log progress for this long, Prism is waiting on a hidden question. */
        static final long STALL_MS = 60_000;
        private static final long POLL_MS = 1_000;
        /** Lines the game logs once its window is up (LWJGL 3 games, then any game at the title screen). */
        static final java.util.regex.Pattern WINDOW_OPEN = java.util.regex.Pattern
                .compile("Backend library: LWJGL|" + PrismSmokeTest.TITLE_SCREEN.pattern());

        private final PrismInstall prism;
        private final String id;
        private final List<String> command;
        private final Path gameDir;
        private Process process;
        private final long started;
        private String detail = "";
        private boolean retried;

        Launch(PrismInstall prism, String id, List<String> command, Path gameDir, Process process, long started) {
            this.prism = prism;
            this.id = id;
            this.command = command;
            this.gameDir = gameDir;
            this.process = process;
            this.started = started;
        }

        /** What went wrong, for the player (the end of Prism's log), after FAILED or NEEDS_ANSWER. */
        public String detail() {
            return detail;
        }

        /**
         * Waits until the game is running, Prism stops, or Prism hangs on a question. Blocks: call it off the UI
         * thread.
         */
        public Outcome waitForGame() throws InterruptedException {
            long lastActivity = System.currentTimeMillis();
            long lastStamp = activityStamp();
            long lastCheck = lastActivity;
            while (true) {
                Thread.sleep(POLL_MS);
                if (gameRunning()) {
                    return Outcome.STARTED;
                }
                if (!process.isAlive() && process.exitValue() != 0) {
                    // "Unable to redirect command to already running instance": another Prism (Prism runs once per
                    // data folder) got the launch but didn't take it. Stop the hidden ones and try once more.
                    if (!retried && System.currentTimeMillis() - started < 30_000) {
                        retried = true;
                        stopHiddenPrisms();
                        try {
                            process = startHidden(command, prism);
                            lastActivity = System.currentTimeMillis();
                            continue;
                        } catch (IOException e) {
                            // report what failed below
                        }
                    }
                    detail = logTail(prism.logFile(), 15);
                    return Outcome.FAILED;
                }
                // exit code 0 without a game: a Prism that was already running took the launch over and is
                // getting it ready; keep watching (the stall check below still applies)
                long now = System.currentTimeMillis();
                if (now - lastCheck < 5_000) {
                    continue; // walking Prism's download folders is the slow part: not every second
                }
                lastCheck = now;
                long stamp = activityStamp();
                if (stamp != lastStamp) {
                    lastStamp = stamp;
                    lastActivity = now;
                } else if (now - lastActivity > STALL_MS) {
                    detail = logTail(prism.logFile(), 15);
                    stopTree(Procs.pid(process));
                    process.destroy();
                    stopHiddenPrisms(); // in case the launch went to one that was already running
                    showPrism();
                    return Outcome.NEEDS_ANSWER;
                }
            }
        }

        /**
         * After {@link Outcome#STARTED}: waits until the game has opened its window (or crashed/closed, or the time is
         * up), so the player isn't left looking at nothing while it loads.
         */
        public void waitForWindow(long timeoutMs) throws InterruptedException {
            Path latest = gameDir.resolve("logs").resolve("latest.log");
            long until = System.currentTimeMillis() + timeoutMs;
            while (System.currentTimeMillis() < until) {
                try {
                    if (Files.exists(latest)) {
                        String text = new String(Files.readAllBytes(latest), java.nio.charset.StandardCharsets.UTF_8);
                        if (WINDOW_OPEN.matcher(text).find() || PrismSmokeTest.CRASHED.matcher(text).find()) {
                            return;
                        }
                    }
                } catch (IOException e) {
                    // being written; look again
                }
                long pid = Procs.pid(process);
                if (!process.isAlive() && (pid < 0 || Procs.descendants(pid).isEmpty())) {
                    return;
                }
                Thread.sleep(500);
            }
        }

        /**
         * After {@link Outcome#STARTED}: waits until the game has closed (crashed or quit). Blocks: call it off the
         * UI thread.
         */
        public void waitForExit() throws InterruptedException {
            Path game;
            try {
                game = gameDir.toRealPath();
            } catch (IOException e) {
                game = gameDir.toAbsolutePath();
            }
            boolean seen = false;
            int goneChecks = 0;
            while (true) {
                Thread.sleep(2_000);
                // by its folder, or by its Prism instance in the command line (Prism may have handed the game a
                // folder path that isn't this one, e.g. through a link): reading the logs while it still runs would
                // make a normal game look crashed
                boolean running = gameProcessIn(game) || gamePid(id, gameDir) > 0;
                seen |= running;
                if (running) {
                    goneChecks = 0;
                    continue;
                }
                // the game is found by the folder it runs in; if it never was, Prism's own process is all there is
                if (seen ? ++goneChecks >= 2 : !process.isAlive()) {
                    return;
                }
            }
        }

        private static boolean gameProcessIn(Path game) {
            for (long pid : Procs.all()) {
                if (game.equals(Procs.cwd(pid)) && isGame(pid)) {
                    return true;
                }
            }
            return false;
        }

        /**
         * @param didNotStart Prism stopped before the game started ({@link Outcome#FAILED})
         * @return what this run left behind: crash report, logs
         */
        public com.atlauncher.crash.CrashLogs crashLogs(boolean didNotStart) {
            com.atlauncher.crash.CrashLogs logs = com.atlauncher.crash.CrashLogs.collect(gameDir, started,
                    prism.logFile());
            logs.didNotStart = didNotStart;
            return logs;
        }

        /** @return seconds since Play */
        public long secondsSinceStart() {
            return (System.currentTimeMillis() - started) / 1000;
        }

        private boolean gameRunning() {
            Path latest = gameDir.resolve("logs").resolve("latest.log");
            try {
                if (Files.exists(latest) && Files.getLastModifiedTime(latest).toMillis() >= started) {
                    return true;
                }
            } catch (IOException e) {
                // keep looking at the processes
            }
            long pid = Procs.pid(process);
            if (pid > 0 && Procs.descendants(pid).stream().anyMatch(Launch::isGame)) {
                return true;
            }
            // the game may belong to a Prism that was already running and was handed this launch
            return gamePid(id, gameDir) > 0;
        }

        static boolean isGame(long pid) {
            String[] cmdline = Procs.cmdline(pid);
            for (String arg : cmdline) {
                if (arg.contains("org.prismlauncher.EntryPoint") || arg.contains("net.minecraft.client")) {
                    return true;
                }
            }
            return cmdline.length > 1 && (cmdline[0].endsWith("/java") || cmdline[0].equals("java"));
        }

        /** Changes while Prism logs or downloads (game, libraries, Java), i.e. while it isn't stuck. */
        private long activityStamp() {
            long stamp = 0;
            try {
                Path log = prism.logFile();
                if (Files.exists(log)) {
                    stamp += Files.size(log);
                }
            } catch (IOException e) {
                // nothing to count
            }
            for (String dir : Arrays.asList("libraries", "assets", "meta", "java", "cache")) {
                Path root = prism.dataDir.resolve(dir);
                if (!Files.isDirectory(root)) {
                    continue;
                }
                try (java.util.stream.Stream<Path> paths = Files.walk(root, 6)) {
                    stamp += paths.filter(Files::isDirectory).mapToLong(p -> {
                        try {
                            return Files.getLastModifiedTime(p).toMillis();
                        } catch (IOException e) {
                            return 0;
                        }
                    }).sum();
                } catch (IOException | java.io.UncheckedIOException e) {
                    // a folder being written to; try again next time
                }
            }
            return stamp;
        }

        /** Opens the same launch where the player can see Prism's question. */
        private void showPrism() {
            try {
                new ProcessBuilder(command).redirectErrorStream(true).redirectOutput(
                        ProcessBuilder.Redirect.appendTo(prism.dataDir.resolve("mcos-play.log").toFile())).start();
            } catch (IOException e) {
                // the error message says what happened
            }
        }

    }

    /**
     * Stops Prisms that an earlier Play started out of sight and that are still running without a game (stuck on a
     * question nobody saw). Prism runs once: a new launch would only be handed to the stuck one.
     */
    /** After the game closed: gives Prism a few seconds to quit by itself, then stops any hidden one left. */
    public static void stopHiddenPrismsLater() throws InterruptedException {
        Thread.sleep(5_000);
        stopHiddenPrisms();
    }

    static void stopHiddenPrisms() {
        for (long pid : Procs.all()) {
            if (isHiddenPrism(pid) && Procs.descendants(pid).stream().noneMatch(Launch::isGame)) {
                stopTree(pid);
            }
        }
    }

    /** Stops a process and everything it started; what doesn't quit within 3 seconds is killed. */
    static void stopTree(long pid) {
        if (pid < 0) {
            return;
        }
        List<Long> all = new ArrayList<>(Procs.descendants(pid));
        all.add(pid);
        for (long p : all) {
            Procs.stop(p);
        }
        long until = System.currentTimeMillis() + 3_000;
        while (all.stream().anyMatch(Procs::alive) && System.currentTimeMillis() < until) {
            try {
                Thread.sleep(100);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                break;
            }
        }
        for (long p : all) {
            if (Procs.alive(p)) {
                Procs.kill(p);
            }
        }
    }

    private static boolean isHiddenPrism(long pid) {
        String cmdline = String.join(" ", Procs.cmdline(pid));
        // every Prism this launcher starts out of sight (Play, the Skin tab's account refresh...): Prism runs once
        // per data folder, so a leftover one would be handed the next launch
        if (!cmdline.toLowerCase(Locale.ENGLISH).contains("prismlauncher") || cmdline.contains("--dir")) {
            return false; // --dir: the Minecraft updater's test runs, which stop themselves
        }
        return Arrays.asList(Procs.environ(pid)).contains("QT_QPA_PLATFORM=offscreen");
    }

    /** Lines Prism logs because its windows go nowhere: never a reason for anything. */
    public static final java.util.regex.Pattern QT_NOISE = java.util.regex.Pattern.compile(
            "This plugin does not support|QLayout: Attempting to add|Component list save performed|"
                    + "dlopen\\(\\) failed|propagateSizeHints|i18n\\.prismlauncher\\.org|Translations Index");

    static String logTail(Path file, int lines) {
        try {
            List<String> all = Files.readAllLines(file, java.nio.charset.StandardCharsets.UTF_8);
            List<String> useful = new ArrayList<>();
            for (String line : all) {
                if (QT_NOISE.matcher(line).find()) {
                    continue;
                }
                if (line.contains("Critical") || line.contains("Warning") || line.contains("rror")
                        || line.contains("ailed")) {
                    useful.add(line.trim());
                }
            }
            if (useful.isEmpty()) {
                useful = all;
            }
            return String.join("\n", useful.subList(Math.max(0, useful.size() - lines), useful.size()));
        } catch (IOException e) {
            return "";
        }
    }

    /**
     * Prism settings that keep it out of sight: no console window, it quits when the game closes (it has no tray
     * icon), and nothing it would ask at start (setup wizard: language, Java, theme) is left unanswered, because
     * nobody could see the question and Prism would wait forever.
     */
    static void hideWindows(PrismInstall prism) throws IOException {
        Path cfg = prism.dataDir.resolve("prismlauncher.cfg");
        List<String> lines = PrismInstance.readLines(cfg);
        java.util.Map<String, String> settings = new java.util.LinkedHashMap<>();
        settings.put("ShowConsole", "false");
        settings.put("ShowConsoleOnError", "false");
        settings.put("AutoCloseConsole", "true");
        settings.put("CloseAfterLaunch", "false");
        settings.put("QuitAfterGameStop", "true");
        settings.putAll(noQuestions(lines));
        byte[] updated = IniFile.set(lines, "General", settings);
        if (!new String(updated, java.nio.charset.StandardCharsets.UTF_8)
                .equals(String.join("\n", lines) + (lines.isEmpty() ? "" : "\n"))) {
            Files.write(cfg, updated);
        }
    }

    /**
     * Answers to everything Prism's setup wizard checks at start (Prism 12: Application::createSetupWizard), keeping
     * the player's own answers where there are some.
     *
     * @param cfg the lines of prismlauncher.cfg
     */
    static java.util.Map<String, String> noQuestions(List<String> cfg) {
        java.util.Map<String, String> settings = new java.util.LinkedHashMap<>();
        // Java: Prism downloads and picks the right Java itself; without this it asks on first start and again
        // every time the computer's name changes
        settings.put("AutomaticJavaDownload", "true");
        settings.put("AutomaticJavaSwitch", "true");
        settings.put("UserAskedAboutAutomaticJavaDownload", "true");
        settings.put("IgnoreJavaWizard", "true");
        if (isEmpty(IniFile.get(cfg, "General", "Language"))) {
            settings.put("Language", "en_US");
        }
        if (isEmpty(IniFile.get(cfg, "General", "ApplicationTheme"))) {
            settings.put("ApplicationTheme", "system");
        }
        if (isEmpty(IniFile.get(cfg, "General", "IconTheme"))) {
            settings.put("IconTheme", "flat");
        }
        if (!isEmpty(IniFile.get(cfg, "General", "PastebinURL"))) {
            settings.put("PastebinURL", null);
        }
        return settings;
    }

    private static boolean isEmpty(String value) {
        return value == null || value.isEmpty();
    }

    /**
     * Flatpak Prism can only follow the link to the game folder if it may see that folder.
     */
    private static void allowFlatpakAccess(Path dir) {
        try {
            new ProcessBuilder("flatpak", "override", "--user", "--filesystem=" + dir.toAbsolutePath(),
                    PrismInstall.FLATPAK_ID).inheritIO().start().waitFor();
        } catch (IOException | InterruptedException e) {
            // Prism will say the folder is missing
        }
    }
}
