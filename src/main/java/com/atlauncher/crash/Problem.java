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

import java.util.Locale;
import java.util.Objects;

/**
 * MC OS crash helper: one thing that went wrong, in words a player without modding knowledge understands.
 */
public final class Problem {
    public enum Kind {
        /** A mod needs another mod that isn't installed. */
        MISSING_MOD,
        /** A mod needs a different version of another mod that is installed. */
        MOD_NEEDS_OTHER_VERSION,
        /** A mod is made for another Minecraft version. */
        WRONG_MINECRAFT,
        /** A mod needs a newer mod loader (Fabric Loader, Quilt Loader...). */
        OLD_LOADER,
        /** The game or a mod needs a newer Java. */
        JAVA_TOO_OLD,
        /** The Java is too new for this (old) Minecraft or mod. */
        JAVA_TOO_NEW,
        /** The game ran out of the memory it was given. */
        OUT_OF_MEMORY,
        /** The game was given more memory than the computer has free. */
        TOO_MUCH_MEMORY,
        /** Two mods don't work together. */
        INCOMPATIBLE,
        /** A mod crashed. */
        MOD_CRASHED,
        /** A settings file of a mod is broken. */
        BROKEN_CONFIG,
        /** The graphics driver couldn't start the game's window or crashed. */
        GRAPHICS,
        /** Downloading the game or its files failed. */
        NO_INTERNET,
        /** Prism Launcher stopped before the game started, for no known reason. */
        PRISM_STOPPED,
        /** Something else: the crash's own description. */
        UNKNOWN
    }

    public final Kind kind;
    /** The mod that has the problem (the one that needs something, or that crashed). */
    public String modId;
    public String modName;
    /** The other mod: the one that is needed or that conflicts. */
    public String otherId;
    public String otherName;
    /** Which version is needed, in Fabric's words ("version 0.5.0 or later", "any version"...). */
    public String versionNeeded;
    /** For Java problems: the Java version needed. */
    public int javaVersion;
    /** For BROKEN_CONFIG: the file, relative to the game folder (config/...). */
    public String file;
    /** For UNKNOWN: what the crash says. */
    public String detail;

    public Problem(Kind kind) {
        this.kind = kind;
    }

    static Problem of(Kind kind, String modId, String modName) {
        Problem problem = new Problem(kind);
        problem.modId = modId;
        problem.modName = modName;
        return problem;
    }

    public String modLabel() {
        return label(modName, modId);
    }

    public String otherLabel() {
        return label(otherName, otherId);
    }

    static String label(String name, String id) {
        if (name != null && !name.isEmpty()) {
            return name;
        }
        if (id == null) {
            return "a mod";
        }
        String known = KnownMods.name(id);
        return known != null ? known : id;
    }

    /** @return one sentence that says what went wrong */
    public String title() {
        switch (kind) {
            case MISSING_MOD:
                return modLabel() + " needs " + otherLabel() + ", which isn't installed.";
            case MOD_NEEDS_OTHER_VERSION:
                return modLabel() + " needs a different version of " + otherLabel() + ".";
            case WRONG_MINECRAFT:
                return modLabel() + " is made for a different Minecraft version.";
            case OLD_LOADER:
                return modLabel() + " needs a newer " + otherLabel() + ".";
            case JAVA_TOO_OLD:
                return (modId == null ? "Minecraft" : modLabel()) + " needs a newer Java"
                        + (javaVersion > 0 ? " (Java " + javaVersion + ")" : "") + ".";
            case JAVA_TOO_NEW:
                return "This Minecraft version doesn't work with the Java it was started with.";
            case OUT_OF_MEMORY:
                return "Minecraft ran out of memory (RAM).";
            case TOO_MUCH_MEMORY:
                return "Minecraft asked for more memory (RAM) than the computer has free.";
            case INCOMPATIBLE:
                return modLabel() + " and " + otherLabel() + " don't work together.";
            case MOD_CRASHED:
                return modLabel() + " crashed the game.";
            case BROKEN_CONFIG:
                return "A settings file is broken: " + file + ".";
            case GRAPHICS:
                return "The graphics driver couldn't run Minecraft.";
            case NO_INTERNET:
                return "Minecraft's files couldn't be downloaded.";
            case PRISM_STOPPED:
                return "Prism Launcher stopped before the game started.";
            default:
                return "Minecraft crashed.";
        }
    }

    /** @return a little more help: why, or what the player can do */
    public String explanation() {
        switch (kind) {
            case MISSING_MOD:
                return "Mods often need a helper mod (a library) to work.";
            case MOD_NEEDS_OTHER_VERSION:
                return "It wants " + (versionNeeded == null ? "another version" : versionNeeded) + " of "
                        + otherLabel() + ".";
            case WRONG_MINECRAFT:
                return "It wants " + (versionNeeded == null ? "another version" : versionNeeded)
                        + " of Minecraft.";
            case OLD_LOADER:
                return "The mod loader is what loads mods into Minecraft.";
            case JAVA_TOO_OLD:
            case JAVA_TOO_NEW:
                return "Java is the program Minecraft runs on.";
            case OUT_OF_MEMORY:
                return "Big mod packs need more memory than the game gets by default.";
            case TOO_MUCH_MEMORY:
                return "Other programs are using the rest, or the setting is higher than the computer's RAM.";
            case INCOMPATIBLE:
                return "Their makers say these two mods can't be used at the same time.";
            case MOD_CRASHED:
                return "A newer version of the mod may fix it. If not, turn the mod off.";
            case BROKEN_CONFIG:
                return "Resetting it gives the mod its default settings back.";
            case GRAPHICS:
                return "Make sure the computer's graphics driver is installed and up to date, then try again."
                        + " Shader and graphics mods can also cause this.";
            case NO_INTERNET:
                return "Check that the computer is connected to the internet, then try again.";
            default:
                return detail == null || detail.isEmpty() ? "No known cause was found." : detail;
        }
    }

    /** Two problems that say the same thing. */
    boolean sameAs(Problem other) {
        return kind == other.kind && eq(modId, other.modId) && eq(otherId, other.otherId) && eq(file, other.file);
    }

    private static boolean eq(String a, String b) {
        return Objects.equals(a == null ? null : a.toLowerCase(Locale.ENGLISH),
                b == null ? null : b.toLowerCase(Locale.ENGLISH));
    }

    @Override
    public String toString() {
        return kind + ": " + title();
    }
}
