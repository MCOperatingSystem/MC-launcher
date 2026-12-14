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
package com.atlauncher.easypacks;

import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.Reader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import com.atlauncher.FileSystem;
import com.atlauncher.Gsons;
import com.atlauncher.managers.LogManager;
import com.atlauncher.network.NetworkClient;

/**
 * Finds the easy setup pack list. In order:
 * <ol>
 * <li>configs/easy-packs.json in the launcher's folder, if it exists (for trying out a list before publishing
 * it)</li>
 * <li>the list in this repository on GitHub, so packs can change without a launcher update</li>
 * <li>the copy built into the launcher, when offline</li>
 * </ol>
 */
public final class EasyPackLists {
    public static final String REMOTE_URL =
            "https://raw.githubusercontent.com/MCOperatingSystem/MC-launcher/main/src/main/resources/easy-packs/packs.json";
    private static final String BUILT_IN = "/easy-packs/packs.json";

    private EasyPackLists() {
    }

    public static Path localOverride() {
        return FileSystem.CONFIGS.resolve("easy-packs.json");
    }

    public static EasyPackList load() {
        Path local = localOverride();
        if (Files.exists(local)) {
            try (Reader reader = Files.newBufferedReader(local, StandardCharsets.UTF_8)) {
                EasyPackList list = usable(Gsons.DEFAULT.fromJson(reader, EasyPackList.class), local.toString());
                if (list != null) {
                    return list;
                }
            } catch (Exception e) {
                LogManager.logStackTrace("Couldn't read " + local, e);
            }
        }

        try {
            EasyPackList list = usable(NetworkClient.get(REMOTE_URL, EasyPackList.class), REMOTE_URL);
            if (list != null) {
                return list;
            }
        } catch (Exception e) {
            LogManager.logStackTrace("Couldn't read " + REMOTE_URL, e);
        }

        return builtIn();
    }

    public static EasyPackList builtIn() {
        try (InputStream stream = EasyPackLists.class.getResourceAsStream(BUILT_IN)) {
            if (stream == null) {
                return new EasyPackList();
            }
            try (Reader reader = new InputStreamReader(stream, StandardCharsets.UTF_8)) {
                EasyPackList list = Gsons.DEFAULT.fromJson(reader, EasyPackList.class);
                return list == null ? new EasyPackList() : list;
            }
        } catch (Exception e) {
            LogManager.logStackTrace("Couldn't read the built in easy pack list", e);
            return new EasyPackList();
        }
    }

    private static EasyPackList usable(EasyPackList list, String from) {
        if (list == null) {
            return null;
        }
        if (!list.problems().isEmpty()) {
            LogManager.error("Not using the easy pack list from " + from + ": " + String.join("; ", list.problems()));
            return null;
        }
        return list;
    }
}
