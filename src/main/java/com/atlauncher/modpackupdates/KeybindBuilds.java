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
import java.io.InputStreamReader;
import java.io.Reader;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

/**
 * MC OS: every instance gets Multi Keybinds and Keybind Profiles (github.com/MCOperatingSystem/multi-keybinds), the build
 * made for its Minecraft version and loader. The newest release lists its builds in builds.json:
 *
 * <pre>
 * {"mod_version": "1.2.0", "builds": [{"minecraft": "1.21.1", "loader": "fabric",
 *   "files": [{"name": "multi-keybinds-1.2.0+1.21.1-fabric.jar", "sha512": "..."}, ...],
 *   "modrinth_requires": ["P7dR8mSH"]}]}
 * </pre>
 */
public class KeybindBuilds {
    static final String REPO = "https://github.com/MCOperatingSystem/multi-keybinds";
    static final String MANIFEST = REPO + "/releases/latest/download/builds.json";

    public static final class Build {
        public final String minecraft;
        public final String loader;
        public final List<ModrinthFileVersion> files = new ArrayList<>();
        public final List<String> modrinthRequires = new ArrayList<>();

        Build(String minecraft, String loader) {
            this.minecraft = minecraft;
            this.loader = loader;
        }
    }

    private final List<Build> builds;

    public KeybindBuilds(List<Build> builds) {
        this.builds = builds;
    }

    /**
     * @return the builds of the newest release, or none if there's no builds.json yet (or no internet)
     */
    public static KeybindBuilds download(String userAgent) {
        try {
            HttpURLConnection connection = AllowedConnections.open(MANIFEST, c -> {
                c.setRequestProperty("User-Agent", userAgent);
                c.setConnectTimeout(20000);
                c.setReadTimeout(30000);
            });
            if (connection.getResponseCode() / 100 != 2) {
                return new KeybindBuilds(new ArrayList<Build>());
            }
            try (InputStream in = connection.getInputStream();
                    Reader reader = new InputStreamReader(in, StandardCharsets.UTF_8)) {
                return parse(JsonParser.parseReader(reader).getAsJsonObject());
            }
        } catch (IOException | RuntimeException e) {
            return new KeybindBuilds(new ArrayList<Build>());
        }
    }

    static KeybindBuilds parse(JsonObject manifest) {
        String modVersion = manifest.get("mod_version").getAsString();
        List<Build> builds = new ArrayList<>();
        for (JsonElement element : manifest.getAsJsonArray("builds")) {
            JsonObject json = element.getAsJsonObject();
            Build build = new Build(json.get("minecraft").getAsString(),
                    json.get("loader").getAsString().toLowerCase(Locale.ENGLISH));
            for (JsonElement fileElement : json.getAsJsonArray("files")) {
                JsonObject file = fileElement.getAsJsonObject();
                String name = file.get("name").getAsString();
                String url = file.has("url") ? file.get("url").getAsString()
                        : REPO + "/releases/download/v" + modVersion + "/" + name;
                ModrinthFileVersion version = new ModrinthFileVersion(null, null, modVersion, name, url,
                        file.has("sha1") ? file.get("sha1").getAsString() : null);
                version.sha512 = file.has("sha512") ? file.get("sha512").getAsString() : null;
                build.files.add(version);
            }
            if (json.has("modrinth_requires")) {
                for (JsonElement id : json.getAsJsonArray("modrinth_requires")) {
                    build.modrinthRequires.add(id.getAsString());
                }
            }
            builds.add(build);
        }
        return new KeybindBuilds(builds);
    }

    public boolean isEmpty() {
        return builds.isEmpty();
    }

    /**
     * @param loaders Modrinth loader names the instance can run, best first
     * @return the build for this Minecraft version and one of the loaders, or null
     */
    public Build find(String minecraftVersion, List<String> loaders) {
        for (String loader : loaders) {
            for (Build build : builds) {
                if (build.minecraft.equals(minecraftVersion) && build.loader.equals(loader)) {
                    return build;
                }
            }
        }
        return null;
    }

    /**
     * @return which of the two mods a file is ("multi-keybinds" or "keybind-profiles"), or null for other files
     */
    public static String modOf(String fileName) {
        String name = fileName.toLowerCase(Locale.ENGLISH);
        if (!name.endsWith(".jar")) {
            return null;
        }
        if (name.startsWith("multi-keybinds-")) {
            return "multi-keybinds";
        }
        if (name.startsWith("keybind-profiles-")) {
            return "keybind-profiles";
        }
        return null;
    }
}
