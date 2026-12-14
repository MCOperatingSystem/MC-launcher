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
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.jar.Manifest;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

/**
 * MC OS crash helper: one mod jar in the game's mods folder, with the mod id, name and version read from the jar
 * itself (fabric.mod.json, quilt.mod.json, mods.toml or neoforge.mods.toml), and the Java packages it holds (to tell
 * which mod a line of a stack trace belongs to).
 */
public final class ModJar {
    private static final Pattern TOML_MOD_ID = Pattern.compile("(?m)^\\s*modId\\s*=\\s*[\"']([^\"']+)[\"']");
    private static final Pattern TOML_NAME = Pattern.compile("(?m)^\\s*displayName\\s*=\\s*[\"']([^\"']+)[\"']");
    private static final Pattern TOML_VERSION = Pattern.compile("(?m)^\\s*version\\s*=\\s*[\"']([^\"']+)[\"']");

    public final Path path;
    public final String id;
    public final String name;
    public final String version;
    /** The mod's id and the ids it also provides (Fabric "provides"). */
    public final Set<String> ids = new HashSet<>();
    /** Every Java package with classes in the jar (not in jars nested inside it). */
    final Set<String> packages = new HashSet<>();

    ModJar(Path path, String id, String name, String version) {
        this.path = path;
        this.id = id;
        this.name = name == null || name.isEmpty() ? id : name;
        this.version = version == null ? "" : version;
        if (id != null) {
            ids.add(id.toLowerCase(Locale.ENGLISH));
        }
    }

    public String fileName() {
        return path.getFileName().toString();
    }

    public boolean hasId(String modId) {
        return modId != null && ids.contains(modId.toLowerCase(Locale.ENGLISH));
    }

    /**
     * @return the mods in the folder (jars that aren't mods are left out), empty if there's no folder
     */
    public static List<ModJar> scan(Path modsDir) {
        List<ModJar> mods = new ArrayList<>();
        if (modsDir == null || !Files.isDirectory(modsDir)) {
            return mods;
        }
        try (DirectoryStream<Path> files = Files.newDirectoryStream(modsDir, "*.jar")) {
            for (Path file : files) {
                ModJar mod = read(file);
                if (mod != null) {
                    mods.add(mod);
                }
            }
        } catch (IOException e) {
            // an unreadable folder: no mods to blame
        }
        return mods;
    }

    /**
     * @return the mod in this jar, or null if it isn't a mod or can't be read
     */
    public static ModJar read(Path file) {
        try (ZipFile zip = new ZipFile(file.toFile())) {
            ModJar mod = null;
            String fabric = text(zip, "fabric.mod.json");
            String quilt = text(zip, "quilt.mod.json");
            String toml = text(zip, "META-INF/neoforge.mods.toml");
            if (toml == null) {
                toml = text(zip, "META-INF/mods.toml");
            }
            if (fabric != null) {
                JsonObject json = JsonParser.parseString(fabric).getAsJsonObject();
                mod = new ModJar(file, string(json, "id"), string(json, "name"), string(json, "version"));
                if (json.has("provides") && json.get("provides").isJsonArray()) {
                    for (JsonElement provided : json.getAsJsonArray("provides")) {
                        if (provided.isJsonPrimitive()) {
                            mod.ids.add(provided.getAsString().toLowerCase(Locale.ENGLISH));
                        }
                    }
                }
            } else if (quilt != null) {
                JsonObject loader = JsonParser.parseString(quilt).getAsJsonObject().getAsJsonObject("quilt_loader");
                JsonObject metadata = loader.has("metadata") ? loader.getAsJsonObject("metadata") : new JsonObject();
                mod = new ModJar(file, string(loader, "id"), string(metadata, "name"), string(loader, "version"));
            } else if (toml != null) {
                String id = first(TOML_MOD_ID, toml);
                String version = first(TOML_VERSION, toml);
                if (version == null || version.contains("${")) {
                    version = manifestVersion(zip);
                }
                mod = new ModJar(file, id, first(TOML_NAME, toml), version);
            }
            if (mod == null || mod.id == null) {
                return null;
            }
            Enumeration<? extends ZipEntry> entries = zip.entries();
            while (entries.hasMoreElements()) {
                String entry = entries.nextElement().getName();
                int slash = entry.lastIndexOf('/');
                if (entry.endsWith(".class") && slash > 0 && !entry.startsWith("META-INF/")) {
                    mod.packages.add(entry.substring(0, slash).replace('/', '.'));
                }
            }
            return mod;
        } catch (IOException | RuntimeException e) {
            return null;
        }
    }

    private static String text(ZipFile zip, String name) throws IOException {
        ZipEntry entry = zip.getEntry(name);
        if (entry == null) {
            return null;
        }
        try (InputStream in = zip.getInputStream(entry)) {
            java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            int read;
            while ((read = in.read(buffer)) > 0) {
                out.write(buffer, 0, read);
            }
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }

    private static String manifestVersion(ZipFile zip) throws IOException {
        ZipEntry entry = zip.getEntry("META-INF/MANIFEST.MF");
        if (entry == null) {
            return null;
        }
        try (InputStream in = zip.getInputStream(entry)) {
            return new Manifest(in).getMainAttributes().getValue("Implementation-Version");
        }
    }

    private static String string(JsonObject json, String key) {
        return json.has(key) && json.get(key).isJsonPrimitive() ? json.get(key).getAsString() : null;
    }

    private static String first(Pattern pattern, String text) {
        Matcher matcher = pattern.matcher(text);
        return matcher.find() ? matcher.group(1) : null;
    }

    @Override
    public String toString() {
        return name + " (" + id + ") " + version + " in " + fileName();
    }
}
