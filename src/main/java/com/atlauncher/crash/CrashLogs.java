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

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.regex.Pattern;

/**
 * MC OS crash helper: what the game left behind after a run: the newest crash report, latest.log, a Java crash file
 * (hs_err_pid*.log), and the end of Prism Launcher's log (for when the game didn't even start).
 */
public final class CrashLogs {
    /** Lines that only show up when the game crashed or refused to start. */
    static final Pattern CRASHED = Pattern.compile(
            "---- Minecraft Crash Report ----|#@!@# Game crashed!|Game crashed! Crash report saved to|"
                    + "net\\.fabricmc\\.loader\\.impl\\.FormattedException|Incompatible mods found!|"
                    + "Mixin apply for mod .* failed|Missing or unsupported mandatory dependencies|"
                    + "A mod crashed on startup!|Failed to start Minecraft!|java\\.lang\\.OutOfMemoryError|"
                    + "Could not find required mod:|Mod resolution failed|Exception in thread \"main\"|"
                    + "Could not reserve enough space for object heap|UnsupportedClassVersionError|"
                    + "Error occurred during initialization of VM|Failed to create the GLFW window");

    public String crashReport;
    public Path crashReportFile;
    public String latestLog;
    public Path latestLogFile;
    public String javaCrash;
    public Path javaCrashFile;
    public String prismLog;
    /** Prism stopped before the game started (so Prism's log says why). */
    public boolean didNotStart;

    /**
     * @param gameDir   the game folder (mods, logs, crash-reports...)
     * @param since     only files written after this (ms since 1970), i.e. by this run
     * @param prismLog  Prism Launcher's log, or null
     */
    public static CrashLogs collect(Path gameDir, long since, Path prismLog) {
        CrashLogs logs = new CrashLogs();
        // file times are often rounded to the second
        long after = since - 2000;
        logs.crashReportFile = newest(gameDir.resolve("crash-reports"), "crash-*.txt", after);
        logs.crashReport = read(logs.crashReportFile, 400_000);
        Path latest = gameDir.resolve("logs").resolve("latest.log");
        if (modifiedAfter(latest, after)) {
            logs.latestLogFile = latest;
            logs.latestLog = read(latest, 2_000_000);
        }
        logs.javaCrashFile = newest(gameDir, "hs_err_pid*.log", after);
        logs.javaCrash = read(logs.javaCrashFile, 200_000);
        if (prismLog != null) {
            logs.prismLog = tail(read(prismLog, 2_000_000), 400);
        }
        return logs;
    }

    /** Lines that only show up when the game itself crashed, whatever happened after. */
    private static final Pattern GAME_CRASHED = Pattern.compile(
            "#@!@# Game crashed!|Game crashed! Crash report saved to|---- Minecraft Crash Report ----");
    /** A log entry line: "[12:00:00] [Render thread/INFO]: ..." */
    private static final Pattern ENTRY = Pattern.compile("^(?:\\[[^\\]]*\\] )?\\[[^\\]]*/(\\w+)\\]");

    /**
     * @return if this run ended in a crash (rather than the player quitting, or the game being closed some other
     *         way)
     */
    public boolean crashed() {
        boolean stopped = latestLog != null && latestLog.contains("Stopping!");
        if (didNotStart) {
            // Prism gave up, but this run's log shows the game did start and was closed normally
            return !stopped;
        }
        if (crashReport != null) {
            // a crash report from the world's server only (the game itself kept going and the player quit normally)
            // was already shown in the game
            return !(stopped && isServerOnlyReport());
        }
        if (latestLog != null && GAME_CRASHED.matcher(latestLog).find()) {
            return true;
        }
        // the game logs "Stopping!" when it's closed normally: errors before it, or Java falling over while it was
        // shutting down (hs_err file), didn't stop anyone from playing
        if (stopped) {
            return false;
        }
        if (javaCrash != null) {
            return true;
        }
        if (latestLog == null) {
            return false;
        }
        if (CRASHED.matcher(latestLog).find()) {
            return true;
        }
        // no "Stopping!": the game was ended from outside (closed by the system, logging out...) or died. Only an
        // error as the very last thing it logged means it died.
        return endsWithError(latestLog);
    }

    private boolean isServerOnlyReport() {
        String name = crashReportFile == null ? "" : crashReportFile.getFileName().toString();
        return name.endsWith("-server.txt") || name.endsWith("-integrated_server.txt")
                || (crashReport != null && crashReport.contains("Thread: Server thread")
                        && !crashReport.contains("Thread: Render thread"));
    }

    static boolean endsWithError(String log) {
        String[] lines = tail(log, 200).split("\n");
        for (int i = lines.length - 1; i >= 0; i--) {
            java.util.regex.Matcher entry = ENTRY.matcher(lines[i]);
            if (entry.find()) {
                String level = entry.group(1);
                return level.equals("FATAL") || level.equals("ERROR");
            }
        }
        return false;
    }

    /** @return everything that was found, to search for known problems */
    public String all() {
        StringBuilder text = new StringBuilder();
        for (String part : Arrays.asList(crashReport, latestLog, javaCrash, prismLog)) {
            if (part != null) {
                text.append(part).append('\n');
            }
        }
        return text.toString();
    }

    /** @return the file a player (or someone helping them) should look at first */
    public Path mainFile() {
        if (crashReportFile != null) {
            return crashReportFile;
        }
        if (javaCrashFile != null) {
            return javaCrashFile;
        }
        return latestLogFile;
    }

    static String tail(String text, int lines) {
        if (text == null) {
            return null;
        }
        List<String> all = Arrays.asList(text.split("\n"));
        return String.join("\n", all.subList(Math.max(0, all.size() - lines), all.size()));
    }

    private static boolean modifiedAfter(Path file, long after) {
        try {
            return Files.isRegularFile(file) && Files.getLastModifiedTime(file).toMillis() >= after;
        } catch (IOException e) {
            return false;
        }
    }

    private static Path newest(Path dir, String glob, long after) {
        if (!Files.isDirectory(dir)) {
            return null;
        }
        Path newest = null;
        long newestTime = after;
        List<Path> files = new ArrayList<>();
        try (DirectoryStream<Path> stream = Files.newDirectoryStream(dir, glob)) {
            stream.forEach(files::add);
        } catch (IOException e) {
            return null;
        }
        for (Path file : files) {
            try {
                long time = Files.getLastModifiedTime(file).toMillis();
                if (time >= newestTime) {
                    newest = file;
                    newestTime = time;
                }
            } catch (IOException e) {
                // gone
            }
        }
        return newest;
    }

    private static String read(Path file, int maxBytes) {
        if (file == null) {
            return null;
        }
        try {
            byte[] bytes = Files.readAllBytes(file);
            int from = Math.max(0, bytes.length - maxBytes);
            // a huge log: its start (mod list, errors at startup) and its end both matter
            if (from > 0) {
                String start = new String(bytes, 0, maxBytes / 4, StandardCharsets.UTF_8);
                return start + "\n...\n" + new String(bytes, from + maxBytes / 4, bytes.length - from - maxBytes / 4,
                        StandardCharsets.UTF_8);
            }
            return new String(bytes, StandardCharsets.UTF_8);
        } catch (IOException e) {
            return null;
        }
    }
}
