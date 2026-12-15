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
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

/**
 * Writes a Prism Launcher instance that plays a game folder kept elsewhere: instance.cfg, mmc-pack.json (Minecraft and
 * loader versions) and "minecraft", a link to the game folder. Prism downloads the game, libraries and loader itself.
 */
public final class PrismInstance {
    private PrismInstance() {
    }

    /** What to write. */
    public static final class Spec {
        public String name;
        public String minecraftVersion;
        /** fabric, quilt, forge, neoforge, or null for vanilla. */
        public String loaderType;
        public String loaderVersion;
        public Integer maximumMemory;
        /** The folder the game runs in (mods, saves, options.txt...). */
        public Path gameDir;
        /** Profile id of the Prism account to play with (so Prism never asks which one), or null. */
        public String account;
        /** The java program to play with, or null to let Prism pick the one Minecraft asks for. */
        public String javaPath;
    }

    /**
     * @return if Prism can run instances with this loader
     */
    public static boolean supportsLoader(String loaderType) {
        return loaderType == null || loaderUid(loaderType) != null;
    }

    public static void write(Path instanceDir, Spec spec) throws IOException {
        String loaderUid = spec.loaderType == null ? null : loaderUid(spec.loaderType);
        if (spec.loaderType != null && loaderUid == null) {
            throw new IOException("Prism Launcher can't run " + spec.loaderType + " instances");
        }
        if (spec.loaderType != null && (spec.loaderVersion == null || spec.loaderVersion.isEmpty())) {
            throw new IOException("The instance doesn't say which " + spec.loaderType + " version it uses");
        }

        Files.createDirectories(instanceDir);
        writePack(instanceDir.resolve("mmc-pack.json"), spec, loaderUid);
        writeConfig(instanceDir.resolve("instance.cfg"), spec);
        link(instanceDir.resolve("minecraft"), spec.gameDir);
    }

    static String loaderUid(String loaderType) {
        switch (loaderType.toLowerCase(Locale.ENGLISH).replace(" ", "")) {
            case "fabric":
                return "net.fabricmc.fabric-loader";
            case "quilt":
                return "org.quiltmc.quilt-loader";
            case "forge":
                return "net.minecraftforge";
            case "neoforge":
                return "net.neoforged";
            default:
                return null;
        }
    }

    /**
     * The launcher saves some Forge and NeoForge versions as "MC-version"; Prism wants just the loader's version.
     */
    static String prismLoaderVersion(String minecraftVersion, String version) {
        String prefix = minecraftVersion + "-";
        return version.startsWith(prefix) ? version.substring(prefix.length()) : version;
    }

    private static void writePack(Path file, Spec spec, String loaderUid) throws IOException {
        JsonArray components = new JsonArray();

        JsonObject minecraft = new JsonObject();
        minecraft.addProperty("uid", "net.minecraft");
        minecraft.addProperty("version", spec.minecraftVersion);
        minecraft.addProperty("important", true);
        components.add(minecraft);

        if (loaderUid != null) {
            if (loaderUid.equals("net.fabricmc.fabric-loader") || loaderUid.equals("org.quiltmc.quilt-loader")) {
                // Fabric and Quilt both run on Fabric's intermediary mappings for that Minecraft version
                JsonObject intermediary = new JsonObject();
                intermediary.addProperty("uid", "net.fabricmc.intermediary");
                intermediary.addProperty("version", spec.minecraftVersion);
                intermediary.addProperty("dependencyOnly", true);
                components.add(intermediary);
            }
            JsonObject loader = new JsonObject();
            loader.addProperty("uid", loaderUid);
            loader.addProperty("version", prismLoaderVersion(spec.minecraftVersion, spec.loaderVersion));
            components.add(loader);
        }

        JsonObject pack = new JsonObject();
        pack.add("components", components);
        pack.addProperty("formatVersion", 1);
        Files.write(file, new GsonBuilder().setPrettyPrinting().create().toJson(pack).getBytes(StandardCharsets.UTF_8));
    }

    /**
     * Sets our keys in instance.cfg and keeps the ones Prism adds (play time, last launch...).
     */
    private static void writeConfig(Path file, Spec spec) throws IOException {
        Map<String, String> values = new LinkedHashMap<>();
        values.put("InstanceType", "OneSix");
        values.put("name", spec.name);
        values.put("ManagedPack", "false");
        if (spec.maximumMemory != null) {
            values.put("OverrideMemory", "true");
            values.put("MaxMemAlloc", String.valueOf(spec.maximumMemory));
            values.put("MinMemAlloc", String.valueOf(Math.min(512, spec.maximumMemory)));
        }
        if (spec.account != null) {
            values.put("UseAccountForInstance", "true");
            values.put("InstanceAccountId", spec.account);
        }
        // Java: Prism's own pick, unless the launcher's crash helper chose one (a mod needing a newer Java than the
        // Minecraft version asks for)
        boolean java = spec.javaPath != null && !spec.javaPath.isEmpty();
        values.put("OverrideJava", String.valueOf(java));
        values.put("OverrideJavaLocation", String.valueOf(java));
        values.put("JavaPath", java ? spec.javaPath : null);
        values.put("IgnoreJavaCompatibility", java ? "true" : null);
        // Fabric shows its own error window when mods don't fit together; the launcher's crash helper explains
        // (and fixes) it instead
        if ("fabric".equals(spec.loaderType)) {
            values.put("OverrideJavaArgs", "true");
            values.put("JvmArgs", "-Dfabric.noGui=true");
        }
        Files.write(file, IniFile.set(readLines(file), "General", values));
    }

    static List<String> readLines(Path file) throws IOException {
        return Files.exists(file) ? Files.readAllLines(file, StandardCharsets.UTF_8) : new ArrayList<String>();
    }

    private static void link(Path link, Path target) throws IOException {
        if (Files.isSymbolicLink(link)) {
            if (Files.readSymbolicLink(link).equals(target)) {
                return;
            }
            Files.delete(link);
        } else if (Files.exists(link, LinkOption.NOFOLLOW_LINKS)) {
            throw new IOException(link + " is a real folder, not MC OS's link to the game folder; leaving it alone");
        }
        Files.createSymbolicLink(link, target);
    }
}
