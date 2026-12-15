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

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * MC OS crash helper: reads a crash report and logs and says what went wrong. Knows the messages of Fabric Loader
 * (0.12 to now), Forge and NeoForge, Java and Mixin, and otherwise blames the mod whose code is at the top of the
 * crash's stack trace.
 */
public final class CrashDiagnosis {
    private static final String MOD = "(?:Mod )?'([^'\\n]*)' \\(([^)\\s]+)\\) (\\S+)";
    private static final String OTHER = "(?:mod )?(?:'([^'\\n]*)' \\(([^)\\s]+)\\)|([\\w.\\-]+))";

    /** Fabric 0.14+: "Mod 'A' (a) 1.0 requires version 2.0 or later of mod 'B' (b), which is missing!" */
    static final Pattern FABRIC_REQUIRES = Pattern.compile(MOD + " requires (.+?) of " + OTHER
            + ", (which is missing|but only the wrong versions? (?:is|are) present: ([^\\n]+?)!|"
            + "which can't be loaded due to other constraints)");
    /** Fabric 0.14+: "Mod 'A' (a) 1.0 is incompatible with any version of mod 'B' (b), ..." */
    static final Pattern FABRIC_BREAKS = Pattern.compile(MOD + " is incompatible with (.+?) of " + OTHER + ",");
    /** Fabric up to 0.13: "Could not find required mod: a requires {b @ [>=1.0]}" */
    static final Pattern FABRIC_OLD_REQUIRES = Pattern
            .compile("Could not find required mod: ([\\w\\-]+) requires \\{([\\w\\-]+) @ \\[([^\\]]*)\\]\\}");
    /** Forge 1.17+ and NeoForge up to 20.4. */
    static final Pattern FORGE_DEPENDENCY = Pattern.compile("Mod ID: '([^']+)', Requested by: '([^']+)', "
            + "Expected range: '([^']*)', Actual version: '([^']*)'");
    /** NeoForge 20.5+: "Mod a requires b 1.0 or above\n Currently, b is not installed" */
    static final Pattern NEOFORGE_REQUIRES = Pattern.compile("Mod ([\\w\\-]+) requires ([\\w\\-]+) ([^\\n]*)\\n\\s*"
            + "Currently, ([\\w\\-]+) is (not installed|[^\\n]+)");
    /** Forge crash reports. */
    static final Pattern FORGE_SUSPECTED = Pattern.compile("Suspected Mods?:\\s*([^\\n]+)");
    static final Pattern FORGE_SUSPECTED_MOD = Pattern.compile("([^,(]+?)\\s*\\(([\\w\\-]+)\\)");
    static final Pattern JAVA_CLASS_VERSION = Pattern
            .compile("UnsupportedClassVersionError.*?class file version (\\d+)(?:\\.\\d+)?");
    static final Pattern JAVA_TOO_NEW = Pattern
            .compile("Unsupported class file major version (\\d+)|Unsupported Java version|"
                    + "java\\.lang\\.ClassCastException: class jdk\\.internal\\.loader\\.ClassLoaders\\$AppClassLoader");
    /** Prism: "...Please switch to one of the following Java versions for this instance:\nJava version 21" */
    static final Pattern PRISM_JAVA = Pattern
            .compile("following Java versions? for this instance:\\s*\\n?\\s*Java version (\\d+)");
    static final Pattern OUT_OF_MEMORY = Pattern.compile("java\\.lang\\.OutOfMemoryError(?!: unable to create)");
    static final Pattern TOO_MUCH_MEMORY = Pattern.compile("Could not reserve enough space for (?:object heap|\\d+KB)|"
            + "There is insufficient memory for the Java Runtime Environment|Invalid maximum heap size");
    static final Pattern MIXIN_MOD = Pattern.compile("Mixin apply for mod ([\\w\\-]+) failed|"
            + "Mixin \\[[^\\]]+\\] from mod ([\\w\\-]+)|[\\w.]+\\.json:[\\w.$]+ from mod ([\\w\\-]+)");
    static final Pattern ENTRYPOINT = Pattern
            .compile("Could not execute entrypoint stage '\\w+' due to errors, provided by '([\\w\\-]+)'");
    /** Fabric's Mixin handler methods carry the mod id: handler$zza000$modid$method */
    static final Pattern MIXIN_HANDLER = Pattern.compile("\\$[a-z]{3}\\d{3}\\$([a-z0-9_\\-]+)\\$");
    static final Pattern FRAME = Pattern.compile("^\\s+at (?:[\\w.\\-]+/)*([\\w$.]+)\\.([\\w$<>]+)\\(", Pattern.MULTILINE);
    static final Pattern CONFIG_FILE = Pattern
            .compile("(config[/\\\\][^\\s:'\"\\]\\[)]+\\.(?:json5?|toml|properties|cfg|ya?ml|txt|snbt))");
    static final Pattern CONFIG_ERROR = Pattern.compile("JsonSyntaxException|MalformedJsonException|ParsingException|"
            + "JsonParseException|Failed to (?:load|read|parse)[^\\n]*config|ConfigLoadingException|"
            + "Error loading config|Failed loading config|IllegalStateException: Not a JSON Object");
    static final Pattern GRAPHICS = Pattern.compile("GLFW error (?:65542|65543)|Pixel format not accelerated|"
            + "WGL: The driver does not appear to support OpenGL|No OpenGL context|GLX: Failed to create context|"
            + "Failed to create the GLFW window|Couldn't set pixel format|"
            + "Minecraft requires OpenGL|OpenGL 3\\.2|libGL error|"
            + "Problematic frame:[^\\n]*(?:nvoglv|atio6axx|ig\\d+icd|libnvidia|_dri\\.so|libGLX|radeonsi|iris_dri)");
    static final Pattern NETWORK = Pattern.compile("(?i)(?:failed to download|network error|host not found|"
            + "HostNotFoundError|UnknownHostException|connection refused|timed out)[^\\n]*");
    static final Pattern DESCRIPTION = Pattern.compile("Description: ([^\\n]+)");
    static final Pattern EXCEPTION_LINE = Pattern.compile("^([\\w.$]+(?:Exception|Error)(?::[^\\n]*)?)$",
            Pattern.MULTILINE);

    /** Packages of the game, Java and the loaders: never the mod to blame. */
    private static final String[] NOT_MODS = { "java.", "javax.", "jdk.", "sun.", "com.sun.", "net.minecraft.",
            "com.mojang.", "net.fabricmc.loader.", "org.quiltmc.loader.", "org.spongepowered.", "org.lwjgl.",
            "io.netty.", "com.google.", "org.apache.", "it.unimi.", "net.minecraftforge.fml.", "cpw.mods.",
            "net.neoforged.fml.", "net.neoforged.neoforge.", "net.minecraftforge.eventbus.", "net.neoforged.bus.",
            "org.objectweb.", "oshi.", "com.llamalad7.mixinextras.", "kotlin.", "org.prismlauncher.",
            "org.multimc.", "net.fabricmc.fabric.impl.base.", "org.slf4j.", "org.joml." };

    private CrashDiagnosis() {
    }

    /**
     * @param logs the run's crash report and logs
     * @param mods the mods in the game's mods folder
     * @return what went wrong, most likely cause first; never empty when the game crashed
     */
    public static List<Problem> diagnose(CrashLogs logs, List<ModJar> mods) {
        String text = logs.all().replaceAll("§.", "").replace("\r", "");
        List<Problem> found = new ArrayList<>();

        dependencies(text, mods, found);
        java(text, found);
        memory(text, found);
        for (Problem problem : config(text)) {
            add(found, problem);
        }
        if (found.isEmpty()) {
            culprits(logs, text, mods, found);
        }
        if (found.isEmpty() && GRAPHICS.matcher(text).find()) {
            add(found, new Problem(Problem.Kind.GRAPHICS));
        }
        if (found.isEmpty() && logs.didNotStart && logs.prismLog != null) {
            Matcher network = NETWORK.matcher(logs.prismLog);
            if (network.find()) {
                Problem problem = new Problem(Problem.Kind.NO_INTERNET);
                problem.detail = network.group().trim();
                add(found, problem);
            }
        }
        if (found.isEmpty() && logs.didNotStart && logs.latestLog == null && logs.crashReport == null) {
            // the game never ran: Prism's own log is all there is, and its window noise is no reason
            Problem stopped = new Problem(Problem.Kind.PRISM_STOPPED);
            stopped.detail = prismReason(logs.prismLog);
            found.add(stopped);
            return found;
        }
        if (found.isEmpty() && logs.crashed()) {
            Problem unknown = new Problem(Problem.Kind.UNKNOWN);
            unknown.detail = summary(logs);
            found.add(unknown);
        }
        return found;
    }

    private static void dependencies(String text, List<ModJar> mods, List<Problem> found) {
        Matcher m = FABRIC_REQUIRES.matcher(text);
        while (m.find()) {
            String otherId = m.group(6) != null ? m.group(6) : m.group(7);
            String otherName = m.group(5);
            boolean missing = m.group(8).startsWith("which is missing");
            requirement(found, mods, m.group(2), m.group(1), otherId, otherName, m.group(4), missing);
        }
        m = FABRIC_OLD_REQUIRES.matcher(text);
        while (m.find()) {
            String needed = m.group(2);
            boolean installed = mods.stream().anyMatch(mod -> mod.hasId(needed));
            requirement(found, mods, m.group(1), null, needed, null, rangeWords(m.group(3)), !installed);
        }
        m = FORGE_DEPENDENCY.matcher(text);
        while (m.find()) {
            boolean missing = m.group(4).contains("MISSING");
            requirement(found, mods, m.group(2), null, m.group(1), null, rangeWords(m.group(3)), missing);
        }
        m = NEOFORGE_REQUIRES.matcher(text);
        while (m.find()) {
            boolean missing = m.group(5).startsWith("not installed");
            requirement(found, mods, m.group(1), null, m.group(2), null, m.group(3).trim(), missing);
        }
        m = FABRIC_BREAKS.matcher(text);
        while (m.find()) {
            Problem problem = Problem.of(Problem.Kind.INCOMPATIBLE, m.group(2), m.group(1));
            problem.otherId = m.group(6) != null ? m.group(6) : m.group(7);
            problem.otherName = m.group(5);
            add(found, problem);
        }
    }

    private static void requirement(List<Problem> found, List<ModJar> mods, String modId, String modName,
            String otherId, String otherName, String range, boolean missing) {
        modName = modName != null ? modName : nameOf(mods, modId);
        otherName = otherName != null ? otherName : nameOf(mods, otherId);
        String other = otherId.toLowerCase(Locale.ENGLISH);
        Problem problem;
        if (other.equals("minecraft")) {
            problem = Problem.of(Problem.Kind.WRONG_MINECRAFT, modId, modName);
        } else if (other.equals("java")) {
            problem = Problem.of(Problem.Kind.JAVA_TOO_OLD, modId, modName);
            problem.javaVersion = firstNumber(range);
        } else if (KnownMods.isLoader(other)) {
            problem = Problem.of(Problem.Kind.OLD_LOADER, modId, modName);
        } else {
            problem = Problem.of(missing ? Problem.Kind.MISSING_MOD : Problem.Kind.MOD_NEEDS_OTHER_VERSION, modId,
                    modName);
        }
        problem.otherId = otherId;
        problem.otherName = otherName;
        problem.versionNeeded = range;
        add(found, problem);
    }

    private static void java(String text, List<Problem> found) {
        Matcher m = JAVA_CLASS_VERSION.matcher(text);
        if (m.find()) {
            Problem problem = new Problem(Problem.Kind.JAVA_TOO_OLD);
            problem.javaVersion = Integer.parseInt(m.group(1)) - 44;
            add(found, problem);
        }
        m = PRISM_JAVA.matcher(text);
        if (m.find()) {
            Problem problem = new Problem(Problem.Kind.JAVA_TOO_OLD);
            problem.javaVersion = Integer.parseInt(m.group(1));
            add(found, problem);
        }
        if (JAVA_TOO_NEW.matcher(text).find() && found.stream().noneMatch(p -> p.kind == Problem.Kind.JAVA_TOO_OLD)) {
            add(found, new Problem(Problem.Kind.JAVA_TOO_NEW));
        }
    }

    private static void memory(String text, List<Problem> found) {
        if (TOO_MUCH_MEMORY.matcher(text).find()) {
            add(found, new Problem(Problem.Kind.TOO_MUCH_MEMORY));
        } else if (OUT_OF_MEMORY.matcher(text).find()) {
            add(found, new Problem(Problem.Kind.OUT_OF_MEMORY));
        }
    }

    static List<Problem> config(String text) {
        List<Problem> problems = new ArrayList<>();
        String[] lines = text.split("\n");
        for (int i = 0; i < lines.length; i++) {
            Matcher file = CONFIG_FILE.matcher(lines[i]);
            if (!file.find() || lines[i].contains("Correcting")) {
                continue;
            }
            boolean error = false;
            for (int j = Math.max(0, i - 2); j < Math.min(lines.length, i + 4) && !error; j++) {
                error = CONFIG_ERROR.matcher(lines[j]).find();
            }
            if (error) {
                Problem problem = new Problem(Problem.Kind.BROKEN_CONFIG);
                problem.file = file.group(1).replace('\\', '/');
                if (problems.stream().noneMatch(problem::sameAs)) {
                    problems.add(problem);
                }
            }
        }
        return problems;
    }

    /** The mods to blame when no message says what's wrong. */
    private static void culprits(CrashLogs logs, String text, List<ModJar> mods, List<Problem> found) {
        Set<String> ids = new LinkedHashSet<>();
        Matcher m = MIXIN_MOD.matcher(text);
        while (m.find()) {
            ids.add(m.group(1) != null ? m.group(1) : m.group(2) != null ? m.group(2) : m.group(3));
        }
        m = ENTRYPOINT.matcher(text);
        while (m.find()) {
            ids.add(m.group(1));
        }
        if (logs.crashReport != null) {
            m = FORGE_SUSPECTED.matcher(logs.crashReport);
            while (m.find()) {
                Matcher mod = FORGE_SUSPECTED_MOD.matcher(m.group(1));
                while (mod.find()) {
                    ids.add(mod.group(2));
                }
            }
        }
        if (ids.isEmpty()) {
            ids.addAll(stackCulprits(firstStackTrace(logs), mods));
        }
        for (String id : ids) {
            if (id == null || KnownMods.isPlatform(id)) {
                continue;
            }
            add(found, Problem.of(Problem.Kind.MOD_CRASHED, id, nameOf(mods, id)));
            if (found.size() >= 2) {
                break;
            }
        }
    }

    /**
     * @return the mods whose code is in the stack trace, top first: by their Mixin handlers, or by the packages of
     *         their classes
     */
    static List<String> stackCulprits(String stackTrace, List<ModJar> mods) {
        Set<String> ids = new LinkedHashSet<>();
        if (stackTrace == null) {
            return new ArrayList<>(ids);
        }
        Matcher frame = FRAME.matcher(stackTrace);
        while (frame.find() && ids.size() < 2) {
            String className = frame.group(1);
            Matcher handler = MIXIN_HANDLER.matcher(frame.group(2));
            if (handler.find() && !KnownMods.isPlatform(handler.group(1))) {
                ids.add(handler.group(1));
                continue;
            }
            if (isNotMod(className)) {
                continue;
            }
            int dot = className.lastIndexOf('.');
            String pkg = dot > 0 ? className.substring(0, dot) : "";
            for (ModJar mod : mods) {
                if (mod.packages.contains(pkg)) {
                    ids.add(mod.id);
                    break;
                }
            }
        }
        return new ArrayList<>(ids);
    }

    private static boolean isNotMod(String className) {
        for (String prefix : NOT_MODS) {
            if (className.startsWith(prefix)) {
                return true;
            }
        }
        return false;
    }

    /** The stack trace of the crash: the crash report's, else the last one in latest.log. */
    static String firstStackTrace(CrashLogs logs) {
        if (logs.crashReport != null) {
            int start = logs.crashReport.indexOf("Description:");
            int end = logs.crashReport.indexOf("A detailed walkthrough of the error");
            if (start >= 0) {
                return logs.crashReport.substring(start, end > start ? end : logs.crashReport.length());
            }
            return logs.crashReport;
        }
        if (logs.latestLog != null) {
            String[] lines = logs.latestLog.split("\n");
            int last = -1;
            for (int i = lines.length - 1; i >= 0; i--) {
                if (lines[i].startsWith("\tat ") || lines[i].startsWith("    at ")) {
                    last = i;
                    break;
                }
            }
            if (last < 0) {
                return null;
            }
            int first = last;
            while (first > 0 && (lines[first - 1].startsWith("\t") || lines[first - 1].startsWith(" ")
                    || lines[first - 1].startsWith("Caused by"))) {
                first--;
            }
            StringBuilder trace = new StringBuilder();
            for (int i = Math.max(0, first - 1); i <= last; i++) {
                trace.append(lines[i]).append('\n');
            }
            return trace.toString();
        }
        return null;
    }

    /** What the crash itself says, shortened, for crashes with no known cause. */
    static String summary(CrashLogs logs) {
        String description = null;
        String exception = null;
        String source = logs.crashReport != null ? logs.crashReport
                : logs.latestLog != null ? CrashLogs.tail(logs.latestLog, 200)
                        : logs.prismLog != null ? CrashLogs.tail(logs.prismLog, 30) : "";
        Matcher m = DESCRIPTION.matcher(source);
        if (m.find()) {
            description = m.group(1).trim();
        }
        m = EXCEPTION_LINE.matcher(source);
        if (m.find()) {
            exception = m.group(1).trim();
        }
        StringBuilder out = new StringBuilder();
        if (description != null) {
            out.append("The crash report says: \"").append(description).append("\"");
        }
        if (exception != null) {
            if (out.length() > 0) {
                out.append(" (");
            }
            out.append(exception.length() > 200 ? exception.substring(0, 200) + "..." : exception);
            if (description != null) {
                out.append(")");
            }
        }
        if (out.length() == 0 && logs.didNotStart && logs.prismLog != null) {
            out.append(prismReason(logs.prismLog));
        }
        return out.toString();
    }

    /** The last few lines of Prism's log that say something (errors, warnings), without its window noise. */
    static String prismReason(String prismLog) {
        List<String> useful = new java.util.ArrayList<>();
        if (prismLog != null) {
            for (String line : prismLog.split("\n")) {
                if (com.atlauncher.prism.PrismBridge.QT_NOISE.matcher(line).find()) {
                    continue;
                }
                if (line.contains("Critical") || line.contains("Warning") || line.contains("rror")
                        || line.contains("ailed")) {
                    useful.add(line.trim());
                }
            }
        }
        if (useful.isEmpty()) {
            return "Its log doesn't say why. Press Play again; if it keeps happening, restart the computer.";
        }
        return String.join("\n", useful.subList(Math.max(0, useful.size() - 5), useful.size()));
    }

    private static String nameOf(List<ModJar> mods, String id) {
        for (ModJar mod : mods) {
            if (mod.hasId(id)) {
                return mod.name;
            }
        }
        return KnownMods.name(id);
    }

    /** Forge's "[1.2,)" in words like Fabric's. */
    static String rangeWords(String range) {
        if (range == null || range.isEmpty() || range.equals("*") || range.equals("[*]")) {
            return "any version";
        }
        Matcher atLeast = Pattern.compile("^>=\\s*(\\S+)$|^\\[([^,\\]]+),\\s*\\)$").matcher(range.trim());
        if (atLeast.find()) {
            return "version " + (atLeast.group(1) != null ? atLeast.group(1) : atLeast.group(2)) + " or later";
        }
        return "version " + range;
    }

    private static int firstNumber(String text) {
        Matcher number = Pattern.compile("(\\d+)").matcher(text == null ? "" : text);
        while (number.find()) {
            int value = Integer.parseInt(number.group(1));
            if (value >= 8) {
                return value;
            }
        }
        return 0;
    }

    private static void add(List<Problem> found, Problem problem) {
        for (Problem existing : found) {
            if (existing.sameAs(problem)) {
                return;
            }
        }
        found.add(problem);
    }
}
