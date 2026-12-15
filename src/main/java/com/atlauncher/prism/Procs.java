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
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Linux processes read from /proc (the launcher still runs on Java 8, which has no ProcessHandle).
 */
final class Procs {
    private static final Path PROC = Paths.get("/proc");

    private Procs() {
    }

    /** @return the pid of a started process, or -1 if it can't be told */
    static long pid(Process process) {
        try {
            return (Long) Process.class.getMethod("pid").invoke(process); // Java 9+
        } catch (ReflectiveOperationException | RuntimeException e) {
            try {
                java.lang.reflect.Field field = process.getClass().getDeclaredField("pid");
                field.setAccessible(true);
                return field.getLong(process);
            } catch (ReflectiveOperationException | RuntimeException e2) {
                return -1;
            }
        }
    }

    /** @return every running pid */
    static List<Long> all() {
        List<Long> pids = new ArrayList<>();
        try (DirectoryStream<Path> dirs = Files.newDirectoryStream(PROC)) {
            for (Path dir : dirs) {
                String name = dir.getFileName().toString();
                if (name.matches("\\d+")) {
                    pids.add(Long.parseLong(name));
                }
            }
        } catch (IOException e) {
            // no /proc: nothing to list
        }
        return pids;
    }

    /** @return the pids started by this one, their children, and so on */
    static List<Long> descendants(long pid) {
        Map<Long, List<Long>> children = new HashMap<>();
        for (long p : all()) {
            long parent = parent(p);
            if (parent > 0) {
                children.computeIfAbsent(parent, k -> new ArrayList<>()).add(p);
            }
        }
        List<Long> out = new ArrayList<>();
        List<Long> todo = new ArrayList<>(children.getOrDefault(pid, new ArrayList<>()));
        while (!todo.isEmpty()) {
            long p = todo.remove(todo.size() - 1);
            out.add(p);
            todo.addAll(children.getOrDefault(p, new ArrayList<>()));
        }
        return out;
    }

    static long parent(long pid) {
        try {
            String stat = new String(Files.readAllBytes(PROC.resolve(String.valueOf(pid)).resolve("stat")),
                    StandardCharsets.UTF_8);
            // "pid (name) state ppid ...": the name can hold spaces and brackets
            String[] rest = stat.substring(stat.lastIndexOf(')') + 2).split(" ");
            return Long.parseLong(rest[1]);
        } catch (IOException | RuntimeException e) {
            return -1;
        }
    }

    /** @return the folder the process runs in, or null if it's gone or not ours */
    static Path cwd(long pid) {
        try {
            return Files.readSymbolicLink(PROC.resolve(String.valueOf(pid)).resolve("cwd"));
        } catch (IOException | RuntimeException e) {
            return null;
        }
    }

    /** @return the command line's arguments (the program first), empty if it's gone or not ours */
    static String[] cmdline(long pid) {
        return read(pid, "cmdline");
    }

    /** @return the environment, empty if it's gone or not ours */
    static String[] environ(long pid) {
        return read(pid, "environ");
    }

    private static String[] read(long pid, String file) {
        try {
            String text = new String(Files.readAllBytes(PROC.resolve(String.valueOf(pid)).resolve(file)),
                    StandardCharsets.UTF_8);
            return text.isEmpty() ? new String[0] : text.split("\0");
        } catch (IOException | RuntimeException e) {
            return new String[0];
        }
    }

    /** @return if the process has ended but its parent hasn't collected it yet */
    static boolean zombie(long pid) {
        try {
            String stat = new String(Files.readAllBytes(PROC.resolve(String.valueOf(pid)).resolve("stat")),
                    StandardCharsets.UTF_8);
            return stat.substring(stat.lastIndexOf(')') + 2).startsWith("Z");
        } catch (IOException | RuntimeException e) {
            return true; // gone
        }
    }

    static boolean alive(long pid) {
        return Files.isDirectory(PROC.resolve(String.valueOf(pid)));
    }

    /** Asks a process to quit (SIGTERM). */
    static void stop(long pid) {
        signal(pid, "-TERM");
    }

    /** Ends a process that didn't quit when asked (SIGKILL). */
    static void kill(long pid) {
        signal(pid, "-KILL");
    }

    private static void signal(long pid, String signal) {
        try {
            new ProcessBuilder("kill", signal, String.valueOf(pid)).start().waitFor();
        } catch (IOException e) {
            // already gone
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
