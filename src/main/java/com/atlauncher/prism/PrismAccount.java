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
import java.io.Reader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

/**
 * MC OS: the Microsoft account the player signed in with. MC OS signs in through the hidden Prism Launcher (the
 * MCOS launcher has no Microsoft sign-in of its own), so the account, and the Minecraft token that lets the launcher
 * change the skin and cape, are read from Prism's accounts.json.
 */
public final class PrismAccount {
    /** A token that runs out sooner than this is refreshed first. */
    private static final long MARGIN_SECONDS = 5 * 60;
    private static final long REFRESH_TIMEOUT_MS = 60_000;

    public final String name;
    /** Profile id, without dashes. */
    public final String uuid;
    final String token;
    /** When the token runs out, in seconds since 1970; 0 if unknown. */
    final long expires;

    PrismAccount(String name, String uuid, String token, long expires) {
        this.name = name;
        this.uuid = uuid;
        this.token = token;
        this.expires = expires;
    }

    /**
     * @return the account Prism plays with, or null if Prism isn't installed or nobody signed in yet
     */
    public static PrismAccount find() {
        PrismInstall prism = PrismInstall.find();
        return prism == null ? null : read(prism);
    }

    static PrismAccount read(PrismInstall prism) {
        String id = prism.playableAccount();
        if (id == null) {
            return null;
        }
        try (Reader reader = Files.newBufferedReader(prism.dataDir.resolve("accounts.json"), StandardCharsets.UTF_8)) {
            return parse(JsonParser.parseReader(reader).getAsJsonObject(), id);
        } catch (Exception e) {
            return null;
        }
    }

    static PrismAccount parse(JsonObject accountsJson, String profileId) {
        if (!accountsJson.has("accounts") || !accountsJson.get("accounts").isJsonArray()) {
            return null;
        }
        for (JsonElement element : accountsJson.getAsJsonArray("accounts")) {
            if (!element.isJsonObject()) {
                continue;
            }
            JsonObject account = element.getAsJsonObject();
            JsonObject profile = object(account, "profile");
            if (profile == null || !profileId.equals(string(profile, "id"))) {
                continue;
            }
            JsonObject ygg = object(account, "ygg");
            String token = ygg == null ? null : string(ygg, "token");
            long expires = 0;
            if (ygg != null && ygg.has("exp") && ygg.get("exp").isJsonPrimitive()) {
                expires = ygg.get("exp").getAsLong();
            } else if (ygg != null && ygg.has("iat") && ygg.get("iat").isJsonPrimitive()) {
                expires = ygg.get("iat").getAsLong() + 24 * 3600;
            }
            String name = string(profile, "name");
            return new PrismAccount(name == null ? "Player" : name, profileId.replace("-", ""), token, expires);
        }
        return null;
    }

    boolean tokenUsable(long nowSeconds) {
        return token != null && !token.isEmpty() && expires - MARGIN_SECONDS > nowSeconds;
    }

    /**
     * @return a Minecraft token for this account that's good for at least a few minutes, or null if there's none.
     *         When the saved one ran out, Prism is started out of sight for a moment: it renews its accounts when it
     *         starts, then it's stopped again.
     */
    public synchronized String freshToken() {
        if (tokenUsable(System.currentTimeMillis() / 1000)) {
            return token;
        }
        PrismInstall prism = PrismInstall.find();
        if (prism == null) {
            return null;
        }
        Process process = null;
        try {
            PrismBridge.hideWindows(prism);
            Path log = prism.dataDir.resolve("mcos-skin.log");
            ProcessBuilder builder = new ProcessBuilder(prism.command).redirectErrorStream(true)
                    .redirectOutput(ProcessBuilder.Redirect.appendTo(log.toFile()));
            builder.environment().put("QT_QPA_PLATFORM", "offscreen");
            process = builder.start();
            long until = System.currentTimeMillis() + REFRESH_TIMEOUT_MS;
            while (System.currentTimeMillis() < until) {
                Thread.sleep(1000);
                PrismAccount now = read(prism);
                if (now != null && uuid.equals(now.uuid) && now.tokenUsable(System.currentTimeMillis() / 1000)) {
                    return now.token;
                }
            }
            return null;
        } catch (IOException e) {
            return null;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return null;
        } finally {
            if (process != null) {
                PrismBridge.stopTree(Procs.pid(process));
            }
        }
    }

    private static JsonObject object(JsonObject parent, String key) {
        return parent.has(key) && parent.get(key).isJsonObject() ? parent.getAsJsonObject(key) : null;
    }

    private static String string(JsonObject parent, String key) {
        JsonElement value = parent.get(key);
        return value == null || !value.isJsonPrimitive() ? null : value.getAsString();
    }
}
