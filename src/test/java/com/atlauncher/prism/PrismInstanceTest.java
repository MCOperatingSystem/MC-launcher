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

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.Map;

import org.junit.jupiter.api.Test;

public class PrismInstanceTest {
    @Test
    public void setsKeysAndKeepsPrismsOwn() {
        Map<String, String> values = new LinkedHashMap<>();
        values.put("name", "My Pack");
        values.put("PreLaunchCommand", null);
        values.put("InstanceType", "OneSix");
        String out = new String(IniFile.set(Arrays.asList("[General]", "name=Old", "totalTimePlayed=42",
                "PreLaunchCommand=sync pull", "", "[Other]", "x=1"), "General", values), StandardCharsets.UTF_8);

        assertEquals("[General]\nname=My Pack\ntotalTimePlayed=42\nInstanceType=OneSix\n\n[Other]\nx=1\n", out);
    }

    @Test
    public void filesWithoutSections() {
        Map<String, String> values = new LinkedHashMap<>();
        values.put("ShowConsole", "false");
        String out = new String(IniFile.set(Arrays.asList("Language=en_US", "ShowConsole=true"), "General", values),
                StandardCharsets.UTF_8);

        assertEquals("Language=en_US\nShowConsole=false\n", out);
    }

    @Test
    public void loaderVersionsForPrism() {
        assertEquals("47.2.0", PrismInstance.prismLoaderVersion("1.20.1", "1.20.1-47.2.0"));
        assertEquals("0.16.9", PrismInstance.prismLoaderVersion("1.21.4", "0.16.9"));
        assertTrue(PrismInstance.supportsLoader("Fabric"));
        assertTrue(PrismInstance.supportsLoader("NeoForge"));
        assertTrue(PrismInstance.supportsLoader(null));
        assertFalse(PrismInstance.supportsLoader("LegacyFabric"));
    }

    @Test
    public void spotsTheTitleScreenAndCrashes() {
        assertTrue(PrismSmokeTest.TITLE_SCREEN.matcher("[12:00:01] [Render thread/INFO]: Sound engine started")
                .find());
        assertTrue(PrismSmokeTest.TITLE_SCREEN.matcher(
                "[Render thread/INFO]: Created: 1024x512x4 minecraft:textures/atlas/blocks.png-atlas").find());
        assertTrue(PrismSmokeTest.IN_WORLD.matcher("[Server thread/INFO]: MCOSTest joined the game").find());
        assertTrue(PrismSmokeTest.CRASHED.matcher("#@!@# Game crashed! Crash report saved to: #@!@# x").find());
        assertFalse(PrismSmokeTest.CRASHED.matcher("[Render thread/INFO]: Loading 92 mods").find());
    }

    @Test
    public void picksAnAccountThatCanPlay() {
        com.google.gson.JsonObject json = com.google.gson.JsonParser.parseString("{\"accounts\":["
                + "{\"type\":\"Offline\",\"active\":true,\"profile\":{\"id\":\"off\"}},"
                + "{\"type\":\"MSA\",\"profile\":{\"id\":\"demo\"},"
                + "\"entitlement\":{\"ownsMinecraft\":false,\"canPlayMinecraft\":false}},"
                + "{\"type\":\"MSA\",\"profile\":{\"id\":\"real\"}}],\"formatVersion\":3}")
                .getAsJsonObject();
        assertEquals("real", PrismInstall.playableAccount(json));
        assertEquals(null, PrismInstall.playableAccount(com.google.gson.JsonParser
                .parseString("{\"accounts\":[{\"type\":\"Offline\",\"profile\":{\"id\":\"off\"}}]}")
                .getAsJsonObject()));
    }

    @Test
    public void answersPrismsSetupQuestions() {
        Map<String, String> fresh = PrismBridge.noQuestions(Arrays.asList("[General]", "ConfigVersion=1.3"));
        assertEquals("true", fresh.get("AutomaticJavaDownload"));
        assertEquals("true", fresh.get("UserAskedAboutAutomaticJavaDownload"));
        assertEquals("en_US", fresh.get("Language"));
        assertEquals("system", fresh.get("ApplicationTheme"));

        Map<String, String> chosen = PrismBridge.noQuestions(Arrays.asList("[General]", "Language=de_DE",
                "ApplicationTheme=dark", "IconTheme=pe_dark", "PastebinURL=https://example.org"));
        assertFalse(chosen.containsKey("Language"));
        assertFalse(chosen.containsKey("ApplicationTheme"));
        assertTrue(chosen.containsKey("PastebinURL"));
    }
}
