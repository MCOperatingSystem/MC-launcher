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
package com.atlauncher.modpackupdates;

import java.io.IOException;
import java.io.InputStream;
import java.io.Reader;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

/**
 * The parts of an instance that the modpack updater needs, read straight from its instance.json so it also works
 * without the launcher's window (when MC-OS Update asks how many updates there are).
 */
public class InstanceSnapshot {
    public final Path dir;
    public final String name;
    public final String minecraftVersion;
    /** fabric, quilt, forge, neoforge... in lower case, or null for none. */
    public final String loaderType;
    public final boolean autoUpdate;
    /** Made in the launcher (not downloaded as a modpack), so it can be moved to a new Minecraft version. */
    public final boolean vanilla;
    public final List<ContentItem> items;
    /** The loader's version as the launcher saved it (Forge and NeoForge ones may start with "MC-"), or null. */
    public String loaderVersion;
    /** The most memory the game may use in MB, if the instance sets its own. */
    public Integer maximumMemory;
    /** The java program the crash helper chose for the instance, or null. */
    public String javaPath;

    InstanceSnapshot(Path dir, String name, String minecraftVersion, String loaderType, boolean autoUpdate,
            boolean vanilla, List<ContentItem> items) {
        this.dir = dir;
        this.name = name;
        this.minecraftVersion = minecraftVersion;
        this.loaderType = loaderType;
        this.autoUpdate = autoUpdate;
        this.vanilla = vanilla;
        this.items = items;
    }

    /**
     * Modpacks are updated automatically if the user said so, and otherwise only Fabric ones.
     */
    public static boolean isAutoUpdatable(Boolean setting, String loaderType) {
        return setting != null ? setting : "fabric".equalsIgnoreCase(loaderType);
    }

    public static List<InstanceSnapshot> readAll(Path instancesDir) throws IOException {
        List<InstanceSnapshot> instances = new ArrayList<>();
        if (!Files.isDirectory(instancesDir)) {
            return instances;
        }

        try (DirectoryStream<Path> dirs = Files.newDirectoryStream(instancesDir)) {
            for (Path dir : dirs) {
                if (Files.exists(dir.resolve("instance.json"))) {
                    try {
                        instances.add(read(dir));
                    } catch (Exception e) {
                        // a broken instance shouldn't stop the others from updating
                    }
                }
            }
        }
        return instances;
    }

    public static InstanceSnapshot read(Path dir) throws IOException {
        JsonObject json;
        try (Reader reader = Files.newBufferedReader(dir.resolve("instance.json"), StandardCharsets.UTF_8)) {
            json = JsonParser.parseReader(reader).getAsJsonObject();
        }

        JsonObject launcher = json.getAsJsonObject("launcher");
        String name = string(launcher, "name");
        String minecraftVersion = string(json, "id");

        String loaderType = null;
        String loaderVersion = null;
        if (launcher.has("loaderVersion") && launcher.get("loaderVersion").isJsonObject()) {
            String type = string(launcher.getAsJsonObject("loaderVersion"), "type");
            loaderType = type == null ? null : type.toLowerCase(Locale.ENGLISH).replace(" ", "");
            loaderVersion = string(launcher.getAsJsonObject("loaderVersion"), "version");
        }

        Boolean autoUpdate = (launcher.has("autoUpdate") && !launcher.get("autoUpdate").isJsonNull())
                ? Boolean.valueOf(launcher.get("autoUpdate").getAsBoolean())
                : null;

        List<ContentItem> items = new ArrayList<>();
        if (launcher.has("mods") && launcher.get("mods").isJsonArray()) {
            for (JsonElement element : launcher.getAsJsonArray("mods")) {
                JsonObject mod = element.getAsJsonObject();
                String file = string(mod, "file");
                String type = string(mod, "type");
                if (file == null || type == null) {
                    continue;
                }
                boolean disabled = mod.has("disabled") && mod.get("disabled").getAsBoolean();
                Path path = filePath(dir, type, file, string(mod, "path"), disabled);
                items.add(new ContentItem(type, file, disabled, path,
                        path != null && Files.isRegularFile(path) ? sha1(path) : null));
            }
        }

        boolean vanilla = launcher.has("vanillaInstance") && launcher.get("vanillaInstance").getAsBoolean();

        InstanceSnapshot snapshot = new InstanceSnapshot(dir, name, minecraftVersion, loaderType,
                isAutoUpdatable(autoUpdate, loaderType), vanilla, items);
        snapshot.loaderVersion = loaderVersion;
        if (launcher.has("maximumMemory") && !launcher.get("maximumMemory").isJsonNull()) {
            snapshot.maximumMemory = launcher.get("maximumMemory").getAsInt();
        }
        if (launcher.has("mcosJavaPath") && launcher.get("mcosJavaPath").isJsonPrimitive()) {
            snapshot.javaPath = launcher.get("mcosJavaPath").getAsString();
        }
        return snapshot;
    }

    /**
     * Where the launcher keeps a file of the given type (same as DisableableMod.getFile).
     */
    static Path filePath(Path instanceDir, String type, String file, String path, boolean disabled) {
        if (disabled) {
            return instanceDir.resolve("disabledmods").resolve(file);
        }
        if (path != null) {
            return instanceDir.resolve(path).resolve(file);
        }
        switch (type) {
            case "mods":
                return instanceDir.resolve("mods").resolve(file);
            case "resourcepack":
                return instanceDir.resolve("resourcepacks").resolve(file);
            case "shaderpack":
                return instanceDir.resolve("shaderpacks").resolve(file);
            default:
                return null;
        }
    }

    static String sha1(Path file) throws IOException {
        try (InputStream in = Files.newInputStream(file)) {
            MessageDigest digest = MessageDigest.getInstance("SHA-1");
            byte[] buffer = new byte[65536];
            int read;
            while ((read = in.read(buffer)) != -1) {
                digest.update(buffer, 0, read);
            }
            StringBuilder hex = new StringBuilder();
            for (byte b : digest.digest()) {
                hex.append(String.format("%02x", b));
            }
            return hex.toString();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    private static String string(JsonObject object, String key) {
        return object.has(key) && !object.get(key).isJsonNull() ? object.get(key).getAsString() : null;
    }
}
