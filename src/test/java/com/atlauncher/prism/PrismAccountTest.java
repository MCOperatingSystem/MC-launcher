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
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

public class PrismAccountTest {
    private static final String ACCOUNTS = "{\"formatVersion\":3,\"accounts\":["
            + "{\"type\":\"Offline\",\"profile\":{\"id\":\"aaa\",\"name\":\"Off\"}},"
            + "{\"type\":\"MSA\",\"active\":true,\"msa\":{\"token\":\"m\"},"
            + "\"ygg\":{\"iat\":1000,\"exp\":87400,\"token\":\"mc-token\"},"
            + "\"profile\":{\"id\":\"0123456789abcdef0123456789abcdef\",\"name\":\"Steve\","
            + "\"skin\":{\"id\":\"s\",\"url\":\"u\",\"variant\":\"CLASSIC\"},\"capes\":[]}}]}";

    @Test
    public void readsTheMinecraftTokenOfTheAccount() {
        JsonObject json = JsonParser.parseString(ACCOUNTS).getAsJsonObject();
        assertEquals("0123456789abcdef0123456789abcdef", PrismInstall.playableAccount(json));

        PrismAccount account = PrismAccount.parse(json, "0123456789abcdef0123456789abcdef");
        assertEquals("Steve", account.name);
        assertEquals("mc-token", account.token);
        assertEquals(87400, account.expires);
        assertTrue(account.tokenUsable(1000));
        assertFalse(account.tokenUsable(87400 - 60));
    }

    @Test
    public void noAccount() {
        assertNull(PrismAccount.parse(JsonParser.parseString(ACCOUNTS).getAsJsonObject(), "nope"));
        assertNull(PrismAccount.parse(new JsonObject(), "x"));
    }
}
