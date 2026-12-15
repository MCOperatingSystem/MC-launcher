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
package com.atlauncher.utils;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Arrays;
import java.util.Collections;

import org.junit.jupiter.api.Test;

import com.atlauncher.data.mcos.McosMod;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

public class McosModsApiTest {
    private static final JsonObject REPO = JsonParser.parseString("{\"name\": \"multi-keybinds\","
            + "\"full_name\": \"MCOperatingSystem/multi-keybinds\", \"description\": \"Many keys\","
            + "\"html_url\": \"https://github.com/MCOperatingSystem/multi-keybinds\"}").getAsJsonObject();

    private static JsonObject release(String... assetNames) {
        JsonArray assets = new JsonArray();
        for (String name : assetNames) {
            JsonObject asset = new JsonObject();
            asset.addProperty("name", name);
            asset.addProperty("browser_download_url", "https://github.com/dl/" + name);
            asset.addProperty("size", 10);
            assets.add(asset);
        }
        JsonObject release = new JsonObject();
        release.addProperty("tag_name", "v1.2.0");
        release.add("assets", assets);
        return release;
    }

    @Test
    public void tellsModsFromApps() {
        assertTrue(McosModsApi.isMod(release("a-1.0+1.21.1-fabric.jar"), Collections.emptyList()));
        assertFalse(McosModsApi.isMod(release("app-1.0-1.x86_64.rpm", "helper.jar"), Collections.emptyList()));
        assertFalse(McosModsApi.isMod(release("app_1.0_amd64.deb", "helper.jar"), Collections.emptyList()));
        assertFalse(McosModsApi.isMod(release("app-1.0-1-x86_64.pkg.tar.zst", "helper.jar"),
                Collections.emptyList()));
        assertFalse(McosModsApi.isMod(release("readme.txt"), Collections.emptyList()));
        assertTrue(McosModsApi.isMod(release("readme.txt"), Collections.singletonList("minecraft-mod")));
    }

    @Test
    public void readsBuildsFromJarNames() {
        McosMod mod = McosModsApi.fromRelease(REPO, release("multi-keybinds-1.2.0+1.21.1-fabric.jar",
                "keybind-profiles-1.2.0+1.21.1-fabric.jar", "multi-keybinds-1.2.0+1.20.1-forge.jar", "notes.txt"),
                null);
        assertEquals("MCOperatingSystem/multi-keybinds", mod.repo);
        assertEquals("v1.2.0", mod.version);
        assertEquals(2, mod.builds.size());
        McosMod.Build fabric = mod.findBuild("1.21.1", Arrays.asList("quilt", "fabric"));
        assertNotNull(fabric);
        assertEquals(2, fabric.files.size());
        assertNull(mod.findBuild("1.21.1", Collections.singletonList("forge")));
        assertNull(mod.findBuild("1.21", Collections.singletonList("fabric")));
    }

    @Test
    public void readsBuildsJson() {
        JsonObject buildsJson = JsonParser.parseString("{\"mod_version\": \"1.2.0\", \"builds\": ["
                + "{\"minecraft\": \"1.21.1\", \"loader\": \"Fabric\", \"files\": [{\"name\": \"x.jar\","
                + "\"sha512\": \"abc\"}, {\"name\": \"missing.jar\"}], \"modrinth_requires\": [\"P7dR8mSH\"]},"
                + "{\"minecraft\": \"1.8.9\", \"loader\": \"ornithe\", \"files\": [{\"name\": \"gone.jar\"}]}]}")
                .getAsJsonObject();
        McosMod mod = McosModsApi.fromRelease(REPO, release("x.jar", "builds.json"), buildsJson);
        assertEquals(1, mod.builds.size());
        McosMod.Build build = mod.findBuild("1.21.1", Collections.singletonList("fabric"));
        assertEquals(1, build.files.size());
        assertEquals("abc", build.files.get(0).sha512);
        assertEquals("https://github.com/dl/x.jar", build.files.get(0).url);
        assertEquals(Collections.singletonList("P7dR8mSH"), build.modrinthRequires);
    }

    @Test
    public void keepsClientModsOffServers() {
        McosMod mod = McosModsApi.fromRelease(REPO, release("x.jar", "builds.json"), JsonParser
                .parseString("{\"side\": \"Client\", \"builds\": []}").getAsJsonObject());
        assertEquals("client", mod.side);
        assertTrue(mod.isFor(false));
        assertFalse(mod.isFor(true));
        mod.side = "both";
        assertTrue(mod.isFor(false));
        assertTrue(mod.isFor(true));
        mod.side = "server";
        assertFalse(mod.isFor(false));
        assertTrue(mod.isFor(true));
        mod.side = null; // older releases don't say: games only
        assertTrue(mod.isFor(false));
        assertFalse(mod.isFor(true));
    }

    @Test
    public void findsTheCoverImage() {
        JsonArray files = JsonParser.parseString("[{\"name\": \"README.md\", \"type\": \"file\"},"
                + "{\"name\": \"Cover Image.PNG\", \"type\": \"file\", \"download_url\": \"https://raw/c.png\"}]")
                .getAsJsonArray();
        assertEquals("https://raw/c.png", McosModsApi.findCover(files));
        assertNull(McosModsApi.findCover(new JsonArray()));
    }
}
